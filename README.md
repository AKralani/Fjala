# Fjala

**Translate subtitles with the help of parallel dialogue.** Give Fjala a primary subtitle track and, optionally, versions of the same scene in other languages. The primary track controls meaning and timing. Parallel tracks help interpret ambiguous words, pronouns and tone. Review the result cue by cue and export a separate file.

Fjala 0.1.0-beta.1 runs on your computer and opens in a browser. It supports **29 target languages**. Albanian is the default. The included benchmark, Kosovo style and additional spelling and agreement checks are specific to Albanian. Quality depends on the model and language pair.

![Fjala editor showing an English source with Italian and Spanish references and an example Albanian translation](docs/translator.jpg)

## Start on Windows

Use a 64-bit Windows PC with [Python 3.13](https://www.python.org/downloads/) and [Node.js 24 with npm](https://nodejs.org/). Install both before running setup. Extract the source ZIP into a writable folder or clone this repository.

1. Run **Setup Fjala.cmd**. It creates a project-local Python environment, installs dependencies, builds the interface and downloads the Windows Vulkan build of [llama.cpp b13721](https://github.com/ggml-org/llama.cpp/releases/tag/b13721). It verifies the archive's SHA-256 before extracting the server. Setup requires internet access.
2. Run **Start Fjala.cmd** and keep the console open. Open [Fjala on localhost](http://127.0.0.1:8787) if the browser does not open automatically.
3. Open **Models**. Choose **Install from Hugging Face** and paste a public GGUF repository URL, or copy a standalone `.gguf` file into `.runtime` and select **Rescan folder**. Choose a trusted model and check its license. Model weights are downloaded separately.
4. In **Translator**, choose your model and target language. Start with **Fast**. Select **Load example** and then **Translate** to replace the illustrative output with a real translation.
5. Pause active work before running **Stop Fjala.cmd**. Closing the browser alone leaves the servers running.

Already using Ollama, LM Studio or another local OpenAI-compatible server? Run `python install.py --external` with Python 3.13. Start your provider, load a model and select that provider in Fjala. See [provider configuration and troubleshooting](docs/guide.md).

## Try a six-cue subtitle job

Open **Batch** and add [gate.en.srt](examples/gate.en.srt), [gate.it.srt](examples/gate.it.srt) and [gate.es.srt](examples/gate.es.srt) from the extracted `examples` folder. Set English as the primary track, then assign Italian and Spanish to their matching tracks. Pick a target language and click **Start translation**.

Fjala matches parallel SRT cues by time overlap. A missing or poorly aligned reference may be skipped. **View entries** shows the translations alongside the originals. Edit the final wording, save your edits and export the result. Check the order, speakers, names and numbers before sharing it.

| Mode | What happens | Network use during translation |
| --- | --- | --- |
| Fast | A local model translates with the active references. | Local provider |
| Balanced | A second pass checks meaning and grammar. | Local provider |
| High quality | The model first analyzes differences, then translates and reviews. | Local provider |
| Google GTX | Google translates the active sources separately. A local judge selects an existing candidate. | Google and the local provider |

**Google GTX is optional and unofficial.** When you confirm a GTX operation, uncached source text goes to Google. Contextual GTX can include neighboring lines. The service may throttle requests or stop working. Check the [Google Terms of Service](https://policies.google.com/terms) before use. Avoid GTX for confidential material. No Google API key is required by this integration. Local modes rely on your chosen provider staying local.

## Models and memory

![Fjala model manager showing example model sizes and GPU settings](docs/models.jpg)

The bundled server loads one model at a time. An example development machine used an RTX 4060 Ti with 8 GB VRAM and 32 GB RAM. For an 8 GB GPU, a 4-bit 7B model with a 4,096-token context is a reasonable starting point. Leave space for the context and runtime. Large models can use system RAM at the cost of speed. Available memory and chat-template support vary by model.

- **Set default** picks the GTX judge. You can change the toolbar model for the current session.
- **Test** runs a six- or eighteen-cue offline Albanian comparison with original dialogue. Try both direct translation and candidate selection. The alternatives include deliberate mistakes. Wording differences alone do not measure accuracy.
- The sliders adjust GPU layers, CPU placement of mixture-of-experts weights and context length. Changes restart the idle model server.
- Removing a model permanently deletes the selected GGUF after filename confirmation. Saved translations remain in the database.

## Data and privacy

Fjala is designed for one trusted local user. Keep the application and inference ports on loopback. **Do not expose them to a network.** Files, saved translations, cached GTX responses and history can contain private text. They are stored unencrypted in `data/` and browser storage. Keep backups separate from the source tree. Deleting a job does not clear the GTX cache or approved translations.

Only share material you have permission to use. The project includes original sample dialogue. Third-party weights, runtime binaries and personal translation archives are excluded.

## Documentation

- [User guide, file formats and troubleshooting](docs/guide.md)
- [Release notes](CHANGELOG.md)
- [Development and tests](CONTRIBUTING.md)
- [Security and private reporting](SECURITY.md)

Fjala's source and original examples use the [ISC license](LICENSE). Dependencies, local model weights and external services have their own licenses and terms.
