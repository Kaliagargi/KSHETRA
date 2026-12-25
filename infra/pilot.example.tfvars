# Copy to pilot.tfvars, which is never committed.
image_tag            = "first"
alarm_email          = "someone@example.org"
database_host        = "kshetra.cluster-xxxx.ap-south-1.rds.amazonaws.com"
database_resource_id = "cluster-XXXX"

# models/v0.1 is experimental and not signed. Without this line the worker refuses to start.
# allow_unsigned_model = true
