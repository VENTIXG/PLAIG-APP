/**
 * Builds the Windows installer: release/AcademicGuard-Setup.exe and release/latest.yml (version and SHA-512 of
 * the installer, read by the auto-updater of installed copies). Run on Windows (the release workflow uses
 * windows-latest) after `npm run stage` and scripts/bundle-runtime.mjs.
 */
const path = require('node:path');
const fs = require('node:fs');
const { build, Platform, Arch } = require('electron-builder');

const desktop = path.join(__dirname, '..');
if (!fs.existsSync(path.join(desktop, 'runtime', 'runtime.json'))) {
  console.error('desktop/runtime is missing: run scripts/bundle-runtime.mjs first');
  process.exit(1);
}

build({
  projectDir: desktop,
  targets: Platform.WINDOWS.createTarget(['nsis'], Arch.x64),
  // writes latest.yml but uploads nothing: the release workflow publishes
  publish: 'never',
})
  .then((files) => {
    console.log('\nBuilt:');
    for (const f of files) console.log(`  ${path.relative(process.cwd(), f)}`);
  })
  .catch((err) => {
    console.error(err);
    process.exit(1);
  });
