# Historical measurements

Files in `results/` record earlier runs on synthetic documents and authored examples. They are not a new execution or certification of the currently published source. No tests, models or application servers were run as part of the initial full-project publication.

Reports retain observed failures and intermediate attempts. Filenames containing `before-guards`, `initial`, or `missing-template` describe older implementations or configurations. An old `running` status is historical output, not an active process. See the [implementation audit](../docs/IMPLEMENTATION_AUDIT.md) and [software design audit](../docs/SOFTWARE_DESIGN_AUDIT.md) for context and remaining validation.

Before publication, absolute OCR asset paths in three reports were replaced by `<local-ocr-assets>` to avoid publishing machine-specific user paths. Recorded timings, outcomes, model revisions and errors were preserved. These reports contain synthetic evidence, not customer invoices or downloaded model weights.

Synthetic success does not establish representative extraction accuracy, model quality, cross-platform support or production readiness. Reproducing measurements requires the applicable local assets, runtime and explicit benchmark commands in the [setup guide](../docs/LOCAL_SETUP.md).
