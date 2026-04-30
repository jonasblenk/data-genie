output "instance_name" {
  value = google_compute_instance.app.name
}

output "instance_zone" {
  value = google_compute_instance.app.zone
}

output "instance_public_ip" {
  value = google_compute_instance.app.network_interface[0].access_config[0].nat_ip
}

output "static_ip" {
  value = google_compute_address.app.address
}

output "app_url" {
  value = "http://${google_compute_address.app.address}"
}
