# The core's sources for the host programs (sourced by tools/build_host.sh and
# tools/fresh_test.sh, from c/): HOST_CORE without bomber.c, which a test that
# runs the match loop itself includes; HOST_TABLES the tile tables they use.
HOST_TABLES="platform/mz/tables.c"
HOST_CORE="core/video.c core/data.c core/game.c core/map.c core/enemy.c core/bomb.c core/player.c core/input.c core/netplay.c"
