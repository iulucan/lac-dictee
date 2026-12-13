# PaddleOCR PP-OCRv6 small

Copyright PaddlePaddle Authors. Distributed under the [Apache License 2.0](LICENSE).
The two unmodified ONNX models are bundled so recognition needs no network access.

* [Detection](https://huggingface.co/PaddlePaddle/PP-OCRv6_small_det_onnx/tree/28fe5895c24fd108c19eb3e8479f4ab385fbfc62) is stored as `det.onnx`. SHA-256 `d73e0058b7a8086bbd57f3d10b8bcd4ff95363f67e06e2762b5e814fe9c9410e`.
* [Recognition](https://huggingface.co/PaddlePaddle/PP-OCRv6_small_rec_onnx/tree/b8f84f0b80c529de40b4fbb3544b84fa7233a513) is stored as `small.onnx`. SHA-256 `5435fd747c9e0efe15a96d0b378d5bd157e9492ed8fd80edf08f30d02fa24634`.
* `characters.json` is the recognition configuration's `PostProcess.character_dict` converted from YAML to JSON, in the original order.
