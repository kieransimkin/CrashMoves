# Release checks

The build follows [Potbot’s release workflow](https://github.com/kieransimkin/potbot/blob/0022b1a/.github/workflows/release.yml) and [archive checks](https://github.com/kieransimkin/potbot/blob/0022b1a/scripts/build_release.py). It pins build tools, separates read and publish permissions, uses a locked build environment and installs the built wheel in a new offline environment outside the checkout. The release job compares downloaded checksums against the verified build.

The Windows test builds a separate DLL with two named exports. It raises a synthetic write exception, catches it and returns 42. The trace must contain both names in order and the calling Python function. The child must exit successfully. This exercises an exception that an application handles normally.

The other tests check grouping across changed addresses, redaction, process results, job attribution, the optional VibeFlow interface and driver output formats. They do not certify every vendor DLL or private symbol. The [architecture diagram](architecture.svg) shows the boundary between local records and shareable fields. Terminal output and synthetic assertions are the evidence for this command-line tool.
