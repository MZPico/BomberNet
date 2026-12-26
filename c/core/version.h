/* The game's version, alone in its file: a release's bump changes nothing else (tools/ci/affected.py: a change of
 * this file runs the builds, their size checks and the host tests only). The release workflow (release.yml)
 * checks a tag vX.Y.Z against it. */
#ifndef VERSION_H
#define VERSION_H
#define GAME_VERSION "0.4.0-rc7"  /* shown on the title (9 characters at most); git tag v0.4.0-rc7 */
typedef char game_version_fits[sizeof(GAME_VERSION) <= 10 ? 1 : -1];   /* the title's room after MZPICO */
#endif
