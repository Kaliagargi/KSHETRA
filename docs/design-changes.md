# What differs from the two design documents

| Design | Built | Why |
|---|---|---|
| Daily update at 2:00 AM | 5:40 AM | The free weather limit restarts at 5:30 AM. See deploy.md. |
| Terraform in small modules | One flat file per part | The parts refer to each other in a circle, which modules cannot do |
| Terraform makes the database | Two documented commands | Terraform does not support this kind of Aurora database yet |
| Models in their own bucket | Model inside the worker's image | One thing less to keep in step; a release moves both |
| Model saved as ONNX or skops | Plain number arrays (`.npz`) | Opening the file can never run code |
| A database user for the planner | The planner uses the worker's | It is the same program |
| Translation library | A small dictionary of our own | Two languages and one page of code |
| Soil type from a soil map | Always "soil unknown", so light, medium and heavy soil are all considered | The download is not approved yet |
