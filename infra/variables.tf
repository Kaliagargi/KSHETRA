variable "region" {
  description = "Data stays in India."
  type        = string
  default     = "ap-south-1"
}

variable "image_tag" {
  description = "Tag of the first images in the image stores. Later versions are set by the deploy workflow."
  type        = string
}

variable "alarm_email" {
  description = "Gets every alarm and cost warning. AWS asks for a confirmation once."
  type        = string
}

variable "database_host" {
  description = "Address of the database's writer. See docs/deploy.md, step 2."
  type        = string
}

variable "database_resource_id" {
  description = "The database's id for login permissions; starts with cluster-."
  type        = string
}

variable "allow_unsigned_model" {
  description = "True only while a person has accepted running a model that is not signed."
  type        = bool
  default     = false
}

variable "map_style_url" {
  type    = string
  default = "https://tiles.openfreemap.org/styles/liberty"
}

variable "centre_name" {
  type    = string
  default = "Kshetra Demo Research Centre"
}

variable "github_repository" {
  description = "Only this repository's `pilot` environment may deploy."
  type        = string
  default     = "Kaliagargi/KSHETRA"
}
