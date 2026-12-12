// Default LLM client. Provider and model are runtime configurable: the Python
// gateway overrides this client through a ClientRegistry built from environment
// settings. Nothing here pins a production model.
//
// `openai-generic` is only a placeholder provider for the generated default;
// the runtime registry supplies the real provider for live calls.
client<llm> SigmintDefault {
  provider openai-generic
  options {
    model env.BAML_LLM_MODEL
    api_key env.BAML_LLM_API_KEY
    base_url env.BAML_LLM_BASE_URL
  }
}
