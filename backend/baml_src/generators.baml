// Python client generation. Pinned to the installed baml-py / baml-cli version.
// Generated output lives in src/app/baml_client and must never be hand-edited.
generator python_client {
  output_type "python/pydantic"
  output_dir "../src/app"
  version "0.226.3"
  default_client_mode "async"
}
