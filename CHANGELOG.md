# Release notes

## 0.1.0-beta.1

First public beta candidate for Windows x64.

- Translate using a primary source and parallel references, with 29 selectable target languages.
- Process SRT, TXT, CSV, XLSX, JSON and XLIFF. Resume interrupted work and edit saved results.
- Filter subtitle entries by uncertainty, source selection and concrete review issues.
- Use local models for translation or opt in to Google GTX for candidate generation with a local judge.
- Install standalone GGUF files, configure GPU and RAM placement and run original offline Albanian comparisons.
- Allow additional time for cold model loads and retry timed-out selection groups in smaller parts.

### Compatibility

Existing jobs, approved translations, glossary entries and cached GTX results without a target language are treated as Albanian. Back up local data before upgrading. Run setup in the updated project and refresh the browser after restarting.

### Limitations

Translation quality varies by language and model. Albanian has additional language-specific checks. The examples exercise a narrow range of dialogue. The app is intended for one local user. It has no hosted multi-user mode. GTX is experimental and can stop working. The Windows installer requires Python 3.13 and Node.js 24.
