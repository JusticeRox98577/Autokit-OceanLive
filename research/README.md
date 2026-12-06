# AutoKit research inputs

These files were supplied for analysis. The Python helpers use Androguard to extract selected classes and string references from a local `AutoKit.apk`. They are separate from the launcher and local service implementation.

The original AutoKit APK is not committed. The inspected sample hash and version are recorded in [validation notes](../docs/VALIDATION.md).

To regenerate the code excerpts, put the sample at `research/AutoKit.apk`, create a Python virtual environment, install `../requirements-research.txt`, then run `find.py`, `find2.py`, and `find3.py` from this directory. Each helper writes its corresponding `autokit_code*.txt` output. The URL lists are supplied string-extraction results; a URL appearing there is not evidence that the APK contacts it during an update.

Decompiler output may have inaccurate types and control flow. The update findings were cross-checked against JADX output and an emulator experiment, as described in the validation record. No additional vehicle behavior should be inferred from the excerpts alone.
