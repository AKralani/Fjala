# Using Fjala

## Local providers

Fjala expects a server on the same computer. In the toolbar choose the provider, then use Settings to check the address and refresh the model list. For a custom model ID, enter it exactly as the provider lists it.

| Provider | Default address | Where to install models |
| --- | --- | --- |
| Built-in llama.cpp | `http://127.0.0.1:8089/v1` | **Models** or the project’s `.runtime` folder |
| Ollama | `http://127.0.0.1:11434` | Ollama |
| LM Studio | `http://127.0.0.1:1234/v1` | LM Studio with its local server enabled |
| OpenAI-compatible | `http://127.0.0.1:8080/v1` | Your local provider |

The built-in server uses a temporary key. For a separate local service that requires a bearer token, supply `FJALA_API_KEY` and `FJALA_KEY_URL` in the launch environment. Use the normalized base address including the API path, with `127.0.0.1` and no trailing slash. Keep credentials out of the repository. Start with `launch.py --external` to skip the bundled server.

### Choosing a model

Use an instruction-tuned model that understands both languages. Start with Fast mode and a short example. Balanced, High quality and Google GTX need a model that can return structured JSON for reviews. A specialist translator may translate well and still struggle to choose among candidates.

For the built-in server, use **Models → Install from Hugging Face**. Enter a public repository URL or `owner/repository`, click **Find model files**, check the exact filename and size, then choose **Download**. Fjala checks the pinned file’s byte count, SHA-256 and GGUF header. This verifies the download, not the publisher’s trustworthiness. Split GGUF files, vision projectors and private or gated downloads are unsupported. You can copy an already downloaded standalone GGUF into `.runtime` and rescan.

Use the sliders for memory settings. Automatic placement is `-1`. Use `0` GPU layers for CPU inference. For dense models leave the MoE setting at zero. Reducing context or GPU layers can help when VRAM is tight. Increasing context increases memory use. The interface reads the configured context for the managed model. Keep the context setting in sync with external servers.

## Translator

The primary source controls meaning. Add versions of the same passage as secondary sources and put the most useful first. Disable a source to keep its text out of the current request. Choose **Translate to**, select a style and click **Translate** or press **Ctrl+Enter**. The example output is illustrative.

Edit the result directly. **Approve** saves the current wording for exact reuse with matching sources, style, applicable glossary terms and target language. **Regenerate** bypasses that memory. History keeps generated results separately from edits. Change target language on the Glossary page to manage its terms and approved translations.

## Batch workflow

- **SRT** uses the primary track’s cue numbers, timing, line breaks and speaker layout. Parallel tracks are aligned by time overlap. Use the same cut and offset. Check scenes where a speaker changed or one track merged two lines.
- **CSV and XLSX** require unique column headings. Use the active workbook sheet. Choose source fields and a distinct output field. Existing target cells can be replaced in the exported copy.
- **JSON** accepts record arrays, a wrapper containing one record array, keyed language records and string dictionaries. A dictionary export replaces translatable strings in the copy.
- **TXT** treats each nonempty line independently. To combine several plain text translations, put aligned lines into a single CSV.
- **XLIFF** writes targets for supported 1.2 translation units and 2.x segments. Check inline codes and any existing target metadata in a copy.

Use UTF-8 or BOM-marked UTF-16. SRT also has a Windows-1252 fallback. For separate files other than two subtitle tracks, map unique shared IDs. Try a small sample before processing complex documents. Keep original files and inspect exports before distribution. Open unfamiliar CSV files as text and disable formula evaluation in spreadsheet software.

**Cancel** stops after the current work unit. **Resume** uses the job’s saved settings. **Retry failed** uses the toolbar settings for failed entries only. The target language must match the original job. Partial exports can contain untranslated text or older targets. Check completion before using a file.

### Review GTX choices

GTX sends active source text to Google after confirmation. A local judge chooses among eligible translations. It cannot repair poor wording in every candidate. **Contextual GTX** adds a pass over complete sentences split across adjacent cues. Google may receive a joined sentence and one neighboring primary cue on each side. Fjala proposes a split back into the original cues. Some scripts without whitespace may have fewer usable splits.

In **Batch → View entries**:

1. Start with **Needs review**, then narrow the list by priority or category. **LLM unsure** shows self-reported uncertainty. **Non-primary** shows where a secondary source won. **Contextual** shows alternative splits.
2. Compare adjacent dialogue and choose an eligible version, or edit the final text. Keep tags, placeholders, speaker turns and line breaks intact.
3. Use **Analyze locally** for an additional opinion on saved wording. Check suggestions yourself, then save edits. A lack of warnings does not establish translation accuracy.

### Troubleshooting

| Symptom | What to check |
| --- | --- |
| No models | Install one, or start your provider and refresh. Installing Fjala does not download weights. |
| Model controls disabled | Finish the active operation. External providers manage their own models. |
| Long first request | Loading from disk can take several minutes. A cold llama.cpp request allows 15 minutes. Warm requests allow 5 minutes. GTX can retry smaller groups using saved candidates. |
| GTX paused | Read the job message. Wait for a cooldown, or resolve the local server or memory issue, then resume. |
| Invalid selection or malformed output | Try a structured-output instruction model. Reduce input size or increase the context and output budget within available memory. |
| No time matches | Confirm both tracks use the same cut and time offset. |
| Cannot start | Check that ports 8787 and 8089 are free and review `data/app.log` and `data/model.log`. Run setup again after updating dependencies. |

### Storage

The launcher uses `models.ini` as defaults, `data/model-settings.json` for overrides and `data/router.ini` for the generated configuration. Local benchmark results are written under `data/`. Stop Fjala before backing up the entire data directory. The database defaults to `data/fjala.sqlite3`. Set `FJALA_DB` to use a separate database. Browser storage also contains the active draft. Clear site data for the app origin if you want to remove it.
