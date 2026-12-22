#!/bin/bash
# The "what changed" job of a workflow: the jobs it needs (tools/ci/affected.py), as run=<json> and the tree's hash as
# tree=<hash> in $GITHUB_OUTPUT.   tools/ci/changes.sh WORKFLOW (build, test, emulators); env GH_TOKEN
#  - a pull request runs the jobs of the platforms it touches (labelled full-ci: all of them);
#  - a push to main runs every job, but for those that already passed on a pull request for this very tree (the
#    tree's hash: the same files, workflows included): its gate job ("... result") left their list as the artifact
#    passed-WORKFLOW-TREE (pull requests from this repository only, not forks);
#  - the nightly run, a manual one, a tag's release run all of them, and so does the release workflow's dry run
#    (a pull request that changes release.yml, tools/set_relay.py or tools/ci/check_release.py: it calls build.yml,
#    test.yml and emulators.yml, whose "what changed" then sees the caller's name, release, and the caller's
#    pull_request event).
set -euo pipefail
wf=$1
cd "$(dirname "$0")/../.."
tree=$(git rev-parse 'HEAD^{tree}')
echo "tree $tree"
[ -z "${GITHUB_OUTPUT:-}" ] || echo "tree=$tree" >> "$GITHUB_OUTPUT"
repo=$GITHUB_REPOSITORY
all=--all; passed=(); files=$(mktemp)
if [ "${GITHUB_WORKFLOW:-}" = release ]; then
  echo "called by the release workflow: every job (its files and tests are the release's)"
elif [ "$GITHUB_EVENT_NAME" = pull_request ]; then
  # (an API call that fails: every job runs, never fewer)
  n=$(jq -r .pull_request.number "$GITHUB_EVENT_PATH")
  if labels=$(gh api "repos/$repo/issues/$n/labels" --jq '.[].name') \
     && gh api "repos/$repo/pulls/$n/files" --paginate --jq '.[] | .filename, (.previous_filename // empty)' > "$files"; then
    grep -qx full-ci <<< "$labels" || all=
    cat "$files"                                # (a renamed file by both its names; the API lists at most 3000 files)
    [ "$(wc -l < "$files")" -lt 3000 ] || all=--all
  else
    echo "::warning::the pull request's labels or files did not come: every job runs"; all=--all; : > "$files"
  fi
elif [ "$GITHUB_EVENT_NAME" = push ] && [ "$GITHUB_REF" = refs/heads/main ]; then
  # the newest unexpired artifact of that name from a pull request run of this repository
  id=$(gh api "repos/$repo/actions/artifacts?name=passed-$wf-$tree&per_page=20" \
         --jq '[.artifacts[] | select(.expired | not) | select(.workflow_run.head_repository_id == .workflow_run.repository_id)]
               | sort_by(.created_at) | last | .id // empty' || true)
  if [ -n "$id" ]; then                         # (anything that fails on the way: every job runs, as without it)
    run=$(gh api "repos/$repo/actions/artifacts/$id" --jq .workflow_run.id || true)
    event=$( [ -n "$run" ] && gh api "repos/$repo/actions/runs/$run" --jq .event || true)
    if [ "$event" != pull_request ]; then
      echo "::warning::the artifact passed-$wf-$tree: its run ($run) is not a pull request's, or did not answer: every job runs"
    else
      d=$(mktemp -d)
      gh api "repos/$repo/actions/artifacts/$id/zip" > "$d/a.zip" && unzip -q -o "$d/a.zip" -d "$d" && [ -s "$d/passed.json" ] \
        && passed=(--passed "$d/passed.json") \
        && echo "this tree passed on a pull request: https://github.com/$repo/actions/runs/$run; its jobs:" && cat "$d/passed.json" \
        || echo "::warning::the artifact passed-$wf-$tree did not download: every job runs"
    fi
  else echo "no pull request passed this tree: every job runs"; fi
fi
python3 tools/ci/test_affected.py
python3 tools/ci/affected.py "$wf" $all "${passed[@]}" < "$files"
