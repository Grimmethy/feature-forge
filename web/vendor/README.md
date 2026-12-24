# Vendored modules

## work-queue (`work-queue/`)

A pinned copy of the public [work-queue](https://github.com/Grimmethy/work-queue) list module. `work-queue/VERSION` names the release.
The copy script is `scripts/vendor.js` of the work-queue repository, not a file of this one. Release 0.1.0 is its tag `v0.1.0`
(commit 35412bc of the work-queue repository). The copied files are not edited here; a change belongs in the work-queue repository.

To update the copy, run the module's copy script from a checkout of the release you want, then commit the folder:

```
cd <work-queue checkout>
git checkout v<version>
node scripts/vendor.js <feature-forge checkout>/web/vendor/work-queue
```

It writes `row-model.js`, `list-renderer.js`, `list-paging.js`, `list-view.js`, `list-view.css`, `LICENSE` and `VERSION`. If the copy stops half
way, `VERSION` reads `(copy incomplete)`: fix the cause and run it again.

`work-queue/index.js` is Feature Forge's own file (the script does not touch it). The page loads it after the four module scripts; in node it is
`require`d. It throws when a part of the module is missing.

Nothing is downloaded at run time and there is no build step.
