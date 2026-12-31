# Versioning

Use one SemVer value in `VERSION`. Increment the prerelease number for each preview shared for review. Use a patch version for fixes, a minor version for compatible features and a major version for incompatible changes. The local beta does not imply a published version.

For a stable release, remove the prerelease suffix, run the offline tests and review the changes. With the owner's explicit publication approval, publish the tested commit, tag that same commit with a matching `vMAJOR.MINOR.PATCH` label and create a non-draft GitHub Release marked latest. Verify the tag matches `VERSION` at the published commit and check Help & About. A branch push or bare tag alone does not constitute a stable release. Keep draft and prerelease builds outside the stable channel.

The app reads `VERSION` at startup. Rebuild the optional launcher to update its Finder metadata. The live Help & About version follows the code, independently of launcher metadata.
