# Tunisian pronunciation data

The reference accent is urban Tunis / Greater Tunis. Keep entries specific to
that variety unless a reviewer confirms they are broadly shared.

`lexicon.json` is the source of truth. Entries record the source spelling,
kind, dialect, language, variants, TTS spelling, optional Latin/IPA references,
validation state, and notes. Add corrections only after a native Tunisian
speaker has compared the intended reading with generated audio.

Production normalization applies only entries with `status: "validated"`.
Unknown words are preserved. `latin_hint` and `ipa` must remain `null` until
validated; the audition-only `آ إغ إس` entry is deliberately excluded from
production. Do not apply غ as a global replacement for ر or other Arabic
letters.

The current entries preserve the existing ARS, CIN, and CNAM behavior. There
are no validated IPA entries yet, so `scripts.build_pls` intentionally refuses
to create or upload a production dictionary until such entries are reviewed.

From `backend`, run `python -m scripts.build_pls` to build a local PLS from
validated IPA entries. `python -m scripts.build_pls --upload` creates a
pronunciation dictionary in the configured ElevenLabs account. Set the
returned dictionary ID and version together in `.env` to enable it in TTS
requests.

`python -m scripts.tts_pls_test` is a separate, paid audition. It creates a
temporary remote dictionary and five TTS clips to compare the baseline, the
acronym-only غ spelling, and IPA matching against spaced Arabic, Latin, and
unspaced Arabic graphemes. The temporary dictionary remains in the account;
the generated files are local and gitignored.
