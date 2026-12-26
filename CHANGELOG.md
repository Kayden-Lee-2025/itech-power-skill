# Changelog

All notable changes to this project are documented here.

## v0.1.0 - 2026-12-26

### Added

- Initial public release of the ITECH power control Agent Skill (`SKILL.md`, `scripts/power.py`, `references/scpi.md`, optional `agents/openai.yaml`).
- `PROVENANCE.md` documenting AI-assisted authoring from ITECH official public documentation and bench observations.
- Offline contract tests using a fake serial port (CRLF framing, channel-1 commands, voltage safety window, cycle restoration and `SYST:LOC` cleanup).
- GitHub Actions CI and issue/PR templates.
- Demo screenshot from real IT-N6323A status output with the serial number redacted.

### Notes

- `scripts/power.py` is kept byte-for-byte identical to the original working script; documentation clarifies that `--status` and `--query` still send `SYST:LOC` on exit.
- Hardware validation was performed on IT-N6323A firmware `1.01.1501-1.01.1301` on 2026-11 to 2026-12. Other models require `*IDN?` and `SYST:ERR?` verification.
- No vendor PDFs, internal handoff notes or company project data are included.
