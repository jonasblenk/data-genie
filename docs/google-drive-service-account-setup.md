# Google Drive Service Account Setup

This document explains how to create a Google service account for Data Genie, grant it the right permissions, and configure domain-wide delegation so Google Drive access runs as a delegated Workspace user instead of as the raw service account.

It covers two separate capabilities:

1. Reading Google Drive and Google Sheets content for indexing and live reads.
2. Optionally reading Google Group memberships later for ACL expansion.

## What Data Genie expects

For Google Drive connectors, Data Genie now supports only this authentication model:

- credential type: `service_account`
- non-empty `delegated_user_email`

With that configuration, Data Genie can issue delegated tokens with these properties:

- `drive.readonly`
- `spreadsheets.readonly`
- `sub=<delegated_user_email>`

In this repo, the delegated user is stored on the connector as `config_json.delegated_user_email`.

If `delegated_user_email` is blank, the connector configuration is invalid and Data Genie rejects it.

The same rule applies to Google Workspace group lookup:

- without `delegated_user_email`, the service account would not act as a delegated Workspace user
- without `delegated_user_email`, it would not be able to perform the delegated Admin SDK group reads needed for user-to-group ACL expansion
- older direct-sharing setups that depended on the raw service account identity are no longer accepted for Google Drive connectors in this app

## Recommended setup

Use this model:

- One Google Cloud project for the integration
- One service account for Data Genie
- Domain-wide delegation enabled on that service account
- One dedicated delegated Workspace user, for example `gdrive-reader@example.com`
- That delegated user has access to the Shared Drives or folders you want to index

This is simpler and safer than impersonating human user accounts.

## Step 1: Create a Google Cloud project

1. Open Google Cloud Console.
2. Create a new project or choose an existing integration project.
3. Make sure billing and admin ownership are handled according to your company policy.

Official reference:

- Google Workspace: Create access credentials
  https://developers.google.com/workspace/guides/create-credentials

## Step 2: Enable the required APIs

Enable these APIs in that project:

- Google Drive API
- Google Sheets API

If you also want backend Google Group lookup for ACL enrichment, also enable:

- Admin SDK API

## Step 3: Create the service account

1. Go to `IAM & Admin` -> `Service Accounts`.
2. Create a service account for Data Genie.
3. Give it a clear name like `data-genie-google-drive`.
4. Create a JSON key only if your deployment model still requires a key file.

Important:

- Prefer storing the JSON in your existing secret manager flow.
- Rotate keys regularly if you use JSON keys.
- If your platform supports Workload Identity Federation, that is generally safer than long-lived keys, but the current Data Genie connector expects service-account-style credentials.

Official reference:

- Google Workspace: Create access credentials
  https://developers.google.com/workspace/guides/create-credentials

## Step 4: Enable domain-wide delegation on the service account

1. Open the service account in Google Cloud Console.
2. Open advanced settings.
3. Enable `Domain-wide delegation`.
4. Copy the service account `Client ID`.

Google’s documented flow:

- The service account page exposes the Client ID under domain-wide delegation.
- You then authorize that Client ID in the Google Workspace Admin console.

Official references:

- Create access credentials
  https://developers.google.com/workspace/guides/create-credentials
- Google Workspace Admin Help: Control API access with domain-wide delegation
  https://support.google.com/a/answer/162106

## Step 5: Authorize the scopes in Google Workspace Admin

In the Google Workspace Admin console:

1. Sign in as a super admin.
2. Go to `Security` -> `Access and data control` -> `API controls` -> `Manage Domain Wide Delegation`.
3. Add a new API client.
4. Paste the service account Client ID.
5. Add the OAuth scopes as a comma-separated list.
6. Save and authorize.

Google notes that changes can take up to 24 hours, though they usually apply faster.

Official references:

- Domain-wide delegation admin steps
  https://support.google.com/a/answer/162106
- Google Workspace credential guide
  https://developers.google.com/workspace/guides/create-credentials

## Required scopes for Google Drive access

For this codebase, the relevant runtime scopes are:

- `https://www.googleapis.com/auth/drive.readonly`
- `https://www.googleapis.com/auth/spreadsheets.readonly`

Why:

- `drive.readonly` is needed to read and download Drive files.
- `spreadsheets.readonly` is needed for Google Sheets content.

Official references:

- Google OAuth scopes list: `drive.readonly`
  https://developers.google.com/identity/protocols/oauth2/scopes
- Google OAuth scopes list: `spreadsheets.readonly`
  https://developers.google.com/identity/protocols/oauth2/scopes

Google’s scope descriptions include:

- `drive.readonly`: see and download all Google Drive files
- `spreadsheets.readonly`: see all Google Sheets spreadsheets

## Optional scopes for Google Group membership lookup

If you later add backend Google Group resolution for ACL expansion, also authorize:

- `https://www.googleapis.com/auth/admin.directory.group.readonly`
- `https://www.googleapis.com/auth/admin.directory.group.member.readonly`

Official references:

- Directory API authorization guide
  https://developers.google.com/workspace/admin/directory/v1/guides/authorizing
- Group member method scopes
  https://developers.google.com/admin-sdk/directory/reference/rest/v1/members/get

Important:

- these scopes are not enough on their own
- the backend must also set `delegated_user_email` so requests run as a Workspace user via domain-wide delegation
- that delegated user must have sufficient Workspace admin rights to read groups and group members

## Step 6: Create the delegated Workspace user

Create or choose a dedicated Workspace user such as:

- `gdrive-reader@example.com`

Recommended properties:

- Not used by a human
- Protected by standard admin controls
- Only granted the minimum access needed to read the target Shared Drives or folders

This user is the identity Data Genie will impersonate when it requests delegated tokens.

## Step 7: Give the delegated user Drive access

Domain-wide delegation does not grant Drive visibility by itself. The delegated user must still be able to access the content in Google Drive.

Grant that delegated user access to the target content:

- Add it to the Shared Drive with viewer or commenter-level access, depending on your policy
- Or share the relevant folders/files to that user
- Or place it in Google Groups that already have the required Drive access

For indexing and document reads, viewer-style access is usually enough.

## Step 8: Store the service account credential for Data Genie

Store the service account JSON as the connector credential value. If you prefer to source it from the environment, inject the variable in your runtime environment and store an explicit `env:VAR_NAME` reference as the connector credential value instead.

In the UI, create or edit the Google Drive connector with:

- `Credential type`: `Service account key`
- `Credential value`: either the raw service account JSON or an explicit env reference such as `env:DRIVE_SA_JSON`
- `Delegated user email`: required; the Workspace user to impersonate, for example `gdrive-reader@example.com`

You can also use a more scope-specific address like `office@example.com` if that is the account you intentionally want to impersonate.

## Step 9: Configure the connector in Data Genie

In the connector settings:

1. Set the Google Drive credential to the service account JSON or an explicit `env:VAR_NAME` reference.
2. Set `Delegated user email`.
3. Keep either:
- a Shared Drive ID
- or one or more managed folder IDs
4. Save the connector.
5. Queue a sync.

Important:

- Changing `delegated_user_email` changes the effective Drive identity.
- In this repo, that is treated as a scope change, so sync state may reset as expected.

## Minimal scope string examples

### Drive-only indexing

```text
https://www.googleapis.com/auth/drive.readonly,
https://www.googleapis.com/auth/spreadsheets.readonly
```

### Drive indexing plus future Google Group lookup

```text
https://www.googleapis.com/auth/drive.readonly,
https://www.googleapis.com/auth/spreadsheets.readonly,
https://www.googleapis.com/auth/admin.directory.group.readonly,
https://www.googleapis.com/auth/admin.directory.group.member.readonly
```

## Verification checklist

Before testing in Data Genie, verify:

- The service account exists
- Domain-wide delegation is enabled on the service account
- The Client ID is authorized in Workspace Admin
- The Drive and Sheets scopes are present
- The delegated user exists
- The delegated user can open the target Shared Drive or folder in Google Drive
- The connector has the correct credential value or `env:` reference
- The connector has the correct `Delegated user email`

## Common failure modes

### Folder names resolve as `null`

Usually one of these:

- the connector was created before the stricter validation was introduced and still has an invalid blank `delegated_user_email`
- The delegated user cannot see the folder
- The domain-wide delegation scopes are missing

### Token exchange succeeds but Drive reads fail with 403

Usually one of these:

- The delegated user does not have Drive access
- The wrong delegated user was configured
- The service account Client ID was not authorized for the required scopes

### Group ACL expansion does not work

Usually one of these:

- the connector was created before the stricter validation was introduced and still has an invalid blank `delegated_user_email`
- Admin SDK API is not enabled
- Directory API scopes were not authorized
- The impersonated admin user does not have enough Workspace admin privileges to read group memberships

## Notes for this codebase

Relevant implementation points:

- Google Drive service-account token building:
  [apps/api/app/connectors/service.py](/home/jonas/code/data-genie/apps/api/app/connectors/service.py)
- Google Drive live-read token building:
  [apps/api/app/connector_tools/google_drive/read.py](/home/jonas/code/data-genie/apps/api/app/connector_tools/google_drive/read.py)
- Google Drive connector UI fields:
  [apps/web/src/features/admin/connectors/connector-form.tsx](/home/jonas/code/data-genie/apps/web/src/features/admin/connectors/connector-form.tsx)

At the time of writing, Data Genie does not automatically resolve arbitrary Google Group memberships into user principals yet. Domain-wide Drive ACLs are already supported through the derived `group:domain:<domain>` principal; arbitrary group ACLs such as `group:office@example.com` require an additional backend group-resolution step.
