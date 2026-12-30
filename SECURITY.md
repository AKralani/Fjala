# Security

Fjala is a single-user desktop workflow with a browser interface. Keep both services on loopback and run them under an ordinary user account. Do not expose the ports through a proxy, container port mapping or tunnel. Local software running under your account can access the application and its data.

## Reporting a problem

Use **Security → Report a vulnerability** on GitHub if private reporting is available. If it is unavailable, open an issue asking the maintainer for a private channel. Leave out exploit details, personal information, private subtitles, access keys and unredacted logs. Include the affected version and operating system in the private report.

## Data boundaries

- Local providers must use loopback URLs. Verify that third-party inference software has remote forwarding disabled before handling sensitive text.
- Google GTX sends uncached source text and, with contextual review, nearby dialogue to Google. Translation requests can appear in network logs. Use a local mode for private material.
- Model searches and downloads contact Hugging Face and its download infrastructure. Use trusted sources. Integrity checks do not establish model safety.
- Local files, drafts and caches are unencrypted. Review files before sharing. Do not commit databases, model files, private archives or credentials.
- The release check is a limited guard against accidental inclusion of private files. Review the Git index and screenshots manually before publishing.
