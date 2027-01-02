Feature: The nightly keeps every governed repository current, through a pull request
  nightly.yml checks out each repository the repos input governs and runs
  `pubrules nightly` there (.github/nightly/update-make.sh), which commits the moved
  pins and the updates and writes the pull request's body. A second job, which alone holds the
  App's key and runs none of that code, keeps
  one pull request per repository. A green one is merged as it was tested, through
  main's merge queue or, where main has none, at the commit CI passed, in every
  repository that releases a package and deploys nothing and every one the state marks,
  and labelled for its release where the repository releases by label, so a person's only
  step is to approve that release. The run ends with one message for all of it. It installs pubrules'
  latest release when its api is the one pubfleet was tested on, else the one the
  latest pubfleet release locks (.github/nightly/install.sh), so each repository
  moves to that pubrules.

  Background:
    Given a scratch directory
    And the program under test is "pubfleet"

  Scenario: The nightly workflow updates one pull request, and merges only what CI passed
    When I parse the workflow "nightly.yml"
    Then it runs by hand and when called, with no schedule of its own
    And its scripts merge only at a commit they name, and never turn on auto-merge
    And its script updates an open pull request before opening one
    And its script re-tests the pins alone when CI fails

  Scenario: The nightly pushes as its GitHub App, one repository at a time
    When I parse the workflow "nightly.yml"
    Then each repository's token comes from the Sustenaut nightly app, for that repository alone
    And the token may write only contents, pull requests and workflows, and read actions
    And without the app it only reports, with a warning

  Scenario: A control plane calls the nightly with a repos input and neutral secrets
    When I parse the workflow "nightly.yml"
    Then it can be called with the input "repos" and the secrets "client-id, app-key, notify-token, notify-user"
    And run by hand it takes the same repos input
    And a repository it can't read for the report doesn't stop the others
    And only what the repos input governs gets a pull request
    And it takes pubfleet's script and wheel from the same latest release, whichever repository calls it
    And the pubrules it installs is install.sh's choice, unless the pubrules input names one

  Scenario: The nightly takes pubrel's latest release when crates.io has it
    Given a fake "crates" service
    And the "crates" service answers "GET /crates/pubrel/0.6.2" with 200 and:
      """
      {"version": {"num": "0.6.2", "yanked": false}}
      """
    When I ask which pubrel to use for the release "v0.6.2"
    Then it succeeds
    And it prints:
      """
      0.6.2
      """
    And stderr is empty
    And the "crates" service was asked "GET /crates/pubrel/0.6.2" with the header "User-Agent" set to "pubfleet-nightly (https://github.com/Sustenaut/pubfleet)"

  Scenario: A release not yet on crates.io gives way to the newest that is, with a warning
    Given a fake "crates" service
    And the "crates" service answers "GET /crates/pubrel/0.6.2" with 404
    And the "crates" service answers "GET /crates/pubrel" with 200 and:
      """
      {"crate": {"max_stable_version": "0.6.1"}}
      """
    When I ask which pubrel to use for the release "v0.6.2"
    Then it succeeds
    And it prints:
      """
      0.6.1
      """
    And stderr mentions "::warning::"
    And stderr mentions "pubrel 0.6.2 is tagged but not on crates.io"
    And the "crates" service was asked "GET /crates/pubrel/0.6.2" with the header "User-Agent" set to "pubfleet-nightly (https://github.com/Sustenaut/pubfleet)"
    And the "crates" service was asked "GET /crates/pubrel" with the header "User-Agent" set to "pubfleet-nightly (https://github.com/Sustenaut/pubfleet)"

  Scenario: A yanked release gives way too
    Given a fake "crates" service
    And the "crates" service answers "GET /crates/pubrel/0.6.2" with 200 and:
      """
      {"version": {"num": "0.6.2", "yanked": true}}
      """
    And the "crates" service answers "GET /crates/pubrel" with 200 and:
      """
      {"crate": {"max_stable_version": "0.6.1"}}
      """
    When I ask which pubrel to use for the release "v0.6.2"
    Then it succeeds
    And it prints:
      """
      0.6.1
      """
    And stderr mentions "::warning::"
    And stderr mentions "not on crates.io"

  Scenario: Without crates.io it tries the latest release, saying so
    Given a fake "crates" service
    And the "crates" service answers "GET /crates/pubrel/0.6.2" with 503
    And the "crates" service answers "GET /crates/pubrel" with 503
    When I ask which pubrel to use for the release "v0.6.2"
    Then it succeeds
    And it prints:
      """
      0.6.2
      """
    And stderr mentions "::warning::"
    And stderr mentions "crates.io didn't answer"

  Scenario: The nightly asks crates.io before installing pubrel
    When I parse the workflow "nightly.yml"
    Then it chooses pubrel with pubrel-version.sh, and installs that version

  Scenario: One failed answer about a release doesn't stop the night
    Given GitHub fails the first 2 questions of the night
    When the report job finds the night's releases
    Then every repository gets the releases GitHub then names

  Scenario: The night doesn't start without the releases
    Given GitHub fails the first 3 questions of the night
    When the report job finds the night's releases
    Then the report job fails and names no release

  Scenario: The nightly installs pubrules' latest release when its api is the one pubfleet was tested on
    Given a stand-in "python"
    And a stand-in "pubfleet"
    And a stand-in "pubrules"
    And a stand-in "gh" that answers in turn:
      | args                                                                  | stdout       |
      | release view --repo Sustenaut/pubrules --json tagName --jq .tagName   | v0.51.0      |
      | release view v0.51.0 --repo Sustenaut/pubrules --json assets --jq *   | sha256:abc12 |
      | release download v0.51.0 --repo Sustenaut/pubrules --pattern pubrules-0.51.0-py3-none-any.whl --dir * |  |
    And a stand-in "sha256sum" that prints "abc12  pubrules-0.51.0-py3-none-any.whl"
    And the environment does not set "PUBRULES_TAG"
    And a file ".github/nightly/install.sh" copied from ".github/nightly/install.sh"
    And the file ".github/nightly/install.sh" is executable
    When I run ".github/nightly/install.sh v0.1.0"
    Then it succeeds
    And "python" was run, in turn, with arguments matching:
      """
      -m pip install --quiet --only-binary :all: --require-hashes -r */scratch/tests/requirements.lock
      -m pip install --quiet --no-deps https://github.com/Sustenaut/pubfleet/releases/download/v0.1.0/pubfleet-0.1.0-py3-none-any.whl
      -m pip install --quiet --no-deps */pubrules-0.51.0-py3-none-any.whl
      """
    And "pubfleet" was run with "pubrules-api --check"
    And it does not print "::warning::"

  Scenario: A latest pubrules whose api changed goes back to the one pubfleet's lock pins, with a warning
    Given a stand-in "python"
    And a stand-in "pubfleet" that answers in turn:
      | args                 | exit | stderr                                       |
      | pubrules-api --check | 1    | confined: tested on one shape, installed is another |
      | --version            | 0    |                                              |
    And a stand-in "pubrules"
    And a stand-in "gh" that answers in turn:
      | args                                                                  | stdout       |
      | release view --repo Sustenaut/pubrules --json tagName --jq .tagName   | v0.51.0      |
      | release view v0.51.0 --repo Sustenaut/pubrules --json assets --jq *   | sha256:abc12 |
      | release download *                                                     |              |
    And a stand-in "sha256sum" that prints "abc12  pubrules-0.51.0-py3-none-any.whl"
    And the environment does not set "PUBRULES_TAG"
    And a file ".github/nightly/install.sh" copied from ".github/nightly/install.sh"
    And the file ".github/nightly/install.sh" is executable
    When I run ".github/nightly/install.sh v0.1.0"
    Then it succeeds
    And "python" was run, in turn, with arguments matching:
      """
      -m pip install --quiet --only-binary :all: --require-hashes -r */scratch/tests/requirements.lock
      -m pip install --quiet --no-deps https://github.com/Sustenaut/pubfleet/releases/download/v0.1.0/pubfleet-0.1.0-py3-none-any.whl
      -m pip install --quiet --no-deps */pubrules-0.51.0-py3-none-any.whl
      -m pip install --quiet --force-reinstall --no-deps --only-binary :all: --require-hashes -r */scratch/tests/requirements.lock
      """
    And it prints "::warning::pubrules v0.51.0 changed what pubfleet imports from pubrules.api"

  Scenario: A latest pubrules wheel whose sha256 differs from GitHub's is not installed
    Given a stand-in "python"
    And a stand-in "pubfleet"
    And a stand-in "pubrules"
    And a stand-in "gh" that answers in turn:
      | args                                                                  | stdout       |
      | release view --repo Sustenaut/pubrules --json tagName --jq .tagName   | v0.51.0      |
      | release view v0.51.0 --repo Sustenaut/pubrules --json assets --jq *   | sha256:abc12 |
      | release download *                                                     |              |
    And a stand-in "sha256sum" that prints "ffff0  pubrules-0.51.0-py3-none-any.whl"
    And the environment does not set "PUBRULES_TAG"
    And a file ".github/nightly/install.sh" copied from ".github/nightly/install.sh"
    And the file ".github/nightly/install.sh" is executable
    When I run ".github/nightly/install.sh v0.1.0"
    Then it succeeds
    And "python" was run, in turn, with arguments matching:
      """
      -m pip install --quiet --only-binary :all: --require-hashes -r */scratch/tests/requirements.lock
      -m pip install --quiet --no-deps https://github.com/Sustenaut/pubfleet/releases/download/v0.1.0/pubfleet-0.1.0-py3-none-any.whl
      """
    And it prints "could not be read and checked against its sha256"

  Scenario: When GitHub doesn't say which pubrules is latest, the nightly stays on the lock's
    Given a stand-in "python"
    And a stand-in "pubfleet"
    And a stand-in "pubrules"
    And a stand-in "gh" that fails, saying "HTTP 502"
    And the environment does not set "PUBRULES_TAG"
    And a file ".github/nightly/install.sh" copied from ".github/nightly/install.sh"
    And the file ".github/nightly/install.sh" is executable
    When I run ".github/nightly/install.sh v0.1.0"
    Then it succeeds
    And "python" was run, in turn, with arguments matching:
      """
      -m pip install --quiet --only-binary :all: --require-hashes -r */scratch/tests/requirements.lock
      -m pip install --quiet --no-deps https://github.com/Sustenaut/pubfleet/releases/download/v0.1.0/pubfleet-0.1.0-py3-none-any.whl
      """
    And it prints "staying on the pubrules pubfleet v0.1.0 is tested with"

  Scenario: The pubrules input moves the repositories to that pubrules instead, with a warning
    Given a stand-in "python"
    And a stand-in "pubfleet"
    And a stand-in "pubrules"
    And the environment sets "PUBRULES_TAG" to "v0.33.1"
    And a file ".github/nightly/install.sh" copied from ".github/nightly/install.sh"
    And the file ".github/nightly/install.sh" is executable
    When I run ".github/nightly/install.sh v0.1.0"
    Then it succeeds
    And "python" was run, in turn, with arguments matching:
      """
      -m pip install --quiet --only-binary :all: --require-hashes -r */scratch/tests/requirements.lock
      -m pip install --quiet --no-deps https://github.com/Sustenaut/pubfleet/releases/download/v0.1.0/pubfleet-0.1.0-py3-none-any.whl
      -m pip install --quiet --no-deps https://github.com/Sustenaut/pubrules/releases/download/v0.33.1/pubrules-0.33.1-py3-none-any.whl
      """
    And it prints "::warning::"
    And it prints "governed repositories move to pubrules v0.33.1"

  Scenario: A pubrules input that is not a release tag is refused
    Given a stand-in "python"
    And a stand-in "pubfleet"
    And a stand-in "pubrules"
    And the environment sets "PUBRULES_TAG" to "main"
    And a file ".github/nightly/install.sh" copied from ".github/nightly/install.sh"
    And the file ".github/nightly/install.sh" is executable
    When I run ".github/nightly/install.sh v0.1.0"
    Then it fails
    And stderr mentions "must be a release tag"
    And "python" was run, in turn, with arguments matching:
      """
      -m pip install --quiet --only-binary :all: --require-hashes -r */scratch/tests/requirements.lock
      -m pip install --quiet --no-deps https://github.com/Sustenaut/pubfleet/releases/download/v0.1.0/pubfleet-0.1.0-py3-none-any.whl
      """

  Scenario: The nightly never moves a repository to an older pubrules
    Given a file "pubrules" holding:
      """
      #!/usr/bin/env bash
      # Managed by pubrules 0.35.0: `pubrules sync` rewrites this file
      """
    And a stand-in "pubrules" that prints "pubrules 0.33.0"
    And a file "not-backwards.sh" copied from ".github/nightly/not-backwards.sh"
    And the file "not-backwards.sh" is executable
    When I run "./not-backwards.sh"
    Then the exit code is 1
    And it prints:
      """
      it runs pubrules 0.35.0, newer than tonight's 0.33.0: not moved back
      """

  Scenario Outline: The same or a newer pubrules goes on
    Given a file "pubrules" holding:
      """
      #!/usr/bin/env bash
      # Managed by pubrules <pinned>: `pubrules sync` rewrites this file
      """
    And a stand-in "pubrules" that prints "pubrules <installed>"
    And a file "not-backwards.sh" copied from ".github/nightly/not-backwards.sh"
    And the file "not-backwards.sh" is executable
    When I run "./not-backwards.sh"
    Then it succeeds

    Examples:
      | pinned | installed |
      | 0.33.0 | 0.36.0    |
      | 0.36.0 | 0.36.0    |
      | 0.9.9  | 0.10.0    |

  Scenario: A repository that pins no pubrules goes on
    Given a stand-in "pubrules" that prints "pubrules 0.33.0"
    And a file "not-backwards.sh" copied from ".github/nightly/not-backwards.sh"
    And the file "not-backwards.sh" is executable
    When I run "./not-backwards.sh"
    Then it succeeds

  Scenario: The update script checks before it moves anything
    When I read the nightly's update script
    Then it runs not-backwards.sh before pubrules nightly

  Scenario: The nightly checks every repository it is given for dependency cycles, apart from the updates
    When I parse the workflow "nightly.yml"
    Then its cycles job runs pubfleet cycles on the repos input
    And the cycles job reads with the nightly app's token for the owner, contents read only
    And the update job does not wait for the cycles job

  # --- The security pass ---------------------------------------------------------------

  Scenario: The security pass raises the copies below a floor in one pull request, and lists what it left
    Given pubrules floors apply raises a copy, reporting "serde_json 1.0.140 -> 1.0.157 in Cargo.lock (RUSTSEC-2026-0649)"
    And pubrules floors apply leaves a copy, reporting "left: serde_json 1.0.157: needs a cargo vet audit"
    When the security pass runs
    Then it opens the pull request "Security: advisory floors" from the branch "pubrules-security"
    And the branch "pubrules-security" carries one commit on main, "Advisory floors"
    And its body lists "serde_json 1.0.140 -> 1.0.157 in Cargo.lock (RUSTSEC-2026-0649)" under "Raised"
    And its body lists "serde_json 1.0.157: needs a cargo vet audit" under "Left, for a person"
    And the message says "advisory floors are green"
    And the message does not say "nights"

  Scenario: A repair on trial makes the green pull request a person's
    Given pubrules floors apply raises a copy, reporting "minimatch 11.0.10 -> 11.0.28 at node_modules/minimatch"
    And a repair at "propose" raised "minimatch", which was held because "an exact npm override holds it"
    And the repository releases a package
    When the security pass runs
    Then the pull request is not queued
    And the message says "with a repair on trial (minimatch: an exact npm override holds it): merge it when you are ready; the bumps wait on it"

  Scenario Outline: A trial that is still open the next night says how its CI stands
    Given pubrules floors apply raises a copy, reporting "minimatch 11.0.10 -> 11.0.28 at node_modules/minimatch"
    And a repair at "propose" raised "minimatch", which was held because "an exact npm override holds it"
    And last night's security pass opened #7 with the same floors
    And CI's result is "<result>"
    When the security pass runs
    Then the message says "<said>"
    And the message says "the bumps wait on it since"

    Examples:
      | result  | said                                                                                 |
      | success | person: advisory floors are green, with a repair on trial                              |
      | failure | failed: advisory floors fail, with a repair on trial (minimatch: an exact npm override holds it): u-failure     |

  Scenario: A repair whose rule is trusted merges as any other green pull request
    Given pubrules floors apply raises a copy, reporting "minimatch 11.0.10 -> 11.0.28 at node_modules/minimatch"
    And a repair at "heal" raised "minimatch", which was held because "an exact npm override holds it"
    And the repository releases a package
    When the security pass runs
    Then the message says "merged: advisory floors are green"

  Scenario: What is left goes to the message with its cause
    Given pubrules floors apply raises a copy, reporting "semver 7.7.0 -> 7.8.6 at node_modules/semver"
    And "tar" is left for the cause "floors/unknown", "what holds it is not known"
    And CI fails
    When the security pass runs
    Then what is told carries the cause "floors/unknown" for "tar"

  Scenario: The floors commit carries a security change row for the package pubrel releases
    Given pubrules floors apply raises a copy, reporting "serde_json 1.0.140 -> 1.0.157 in Cargo.lock (RUSTSEC-2026-0649)"
    And the repository releases a package with pubrel
    When the security pass runs
    Then the branch "pubrules-security" carries one commit on main, "Advisory floors"
    And that commit carries a "security" change row saying "Raise locked dependencies to the fleet's advisory floors"

  Scenario: A change row that can't be recorded withholds no floor, and the body says so
    Given pubrules floors apply raises a copy, reporting "serde_json 1.0.140 -> 1.0.157 in Cargo.lock (RUSTSEC-2026-0649)"
    And pubrules record fails, saying "no pubrel.toml"
    When the security pass runs
    Then it opens the pull request "Security: advisory floors" from the branch "pubrules-security"
    And the branch "pubrules-security" carries one commit on main, "Advisory floors"
    And its body lists "change row not recorded: pubrel check: no pubrel.toml" under "Left, for a person"

  Scenario: A night with the same floors and a new change row still leaves the open pull request alone
    Given pubrules floors apply raises a copy, reporting "serde_json 1.0.140 -> 1.0.157 in Cargo.lock (RUSTSEC-2026-0649)"
    And the repository releases a package with pubrel
    And last night's security pass opened #7 with the same floors
    When the security pass runs
    Then it neither pushes, edits nor tells, and says #7 already carries tonight's floors

  Scenario: From its third night open, the message says the bumps wait on it
    Given pubrules floors apply raises a copy, reporting "serde_json 1.0.140 -> 1.0.157 in Cargo.lock (RUSTSEC-2026-0649)"
    And the security pull request #5 has been open for 3 nights
    When the security pass runs
    Then it edits #5 instead of opening another
    And the message says "open for 3 nights, and the bumps wait on it"

  Scenario: On its second night open, the message does not escalate
    Given pubrules floors apply raises a copy, reporting "serde_json 1.0.140 -> 1.0.157 in Cargo.lock (RUSTSEC-2026-0649)"
    And the security pull request #5 has been open for 2 nights
    When the security pass runs
    Then it edits #5 instead of opening another
    And the message does not say "nights"

  Scenario: A night that brings the same floors leaves the open pull request and its CI alone
    Given pubrules floors apply raises a copy, reporting "serde_json 1.0.140 -> 1.0.157 in Cargo.lock (RUSTSEC-2026-0649)"
    And last night's security pass opened #7 with the same floors
    When the security pass runs
    Then it neither pushes, edits nor tells, and says #7 already carries tonight's floors

  Scenario: When nothing is below a floor, the open security pull request is closed
    Given the security pull request #5 has been open for 1 nights
    When the security pass runs
    Then it closes #5, saying main is at or above every floor

  Scenario Outline: A repository that only gets <copies> has no pull request for it, so its bumps don't wait
    Given pubrules floors apply only copies <copies>
    And the run's passes are "<passes>"
    When the security pass runs
    Then it opens no pull request, and says "no locked copy is below a floor"

    Examples: The bumps' pull request carries the file in
      | passes   | copies              |
      | security | the floors file     |
      | security | a newer floors file |
      | all      | the floors file     |
      | all      | a newer floors file |

  Scenario: A security pull request left with only the floors file is closed, so the bumps go on
    Given pubrules floors apply only copies the floors file
    And the security pull request #5 has been open for 1 nights
    And the run's passes are "all"
    When the security pass runs
    Then it closes #5, saying main is at or above every floor

  Scenario: A copy left for a person is told, with no pull request for the floors file alone
    Given pubrules floors apply only copies the floors file
    And pubrules floors apply leaves a copy, reporting "left: serde_json 1.0.140: needs a requirement change"
    And the run's passes are "security"
    When the security pass runs
    Then it opens no pull request, and says "no locked copy moved; left:"
    And the message says "serde_json 1.0.140: needs a requirement change"

  Scenario: A raised copy gets its pull request when a new floor started the run
    Given pubrules floors apply raises a copy, reporting "serde_json 1.0.140 -> 1.0.157 in Cargo.lock (RUSTSEC-2026-0649)"
    And pubrules floors apply also copies the floors file
    And the run's passes are "security"
    When the security pass runs
    Then it opens the pull request "Security: advisory floors" from the branch "pubrules-security"

  Scenario: Without a floors file there is no security pass
    Given no floors file is handed in
    When a repository's jobs run with the passes "all"
    Then it ran "updates-make updates"

  Scenario: The bumps wait for the floors, and the workflow runs both passes
    When I parse the workflow "nightly.yml"
    Then the update script waits while the security pull request is open
    And the floors input is checked by pubfleet floors before the pass reads it

  # --- Passes: one run, or each on its own schedule --------------------------------------

  Scenario Outline: The passes input picks which passes a run makes
    When a repository's jobs run with the passes "<passes>"
    Then it ran "<ran>"

    Examples:
      | passes   | ran                                         |
      | all      | security-make security updates-make updates |
      | security | security-make security                      |
      | updates  | updates-make updates                        |

  Scenario Outline: The updates run whatever became of the security pass
    Given <what>
    When a repository's jobs run with the passes "all"
    Then it ran "security-make security updates-make updates"

    Examples:
      | what                               |
      | the security pass fails            |
      | the security pass's first half fails |

  Scenario: While the security pull request is open, no updates are made, and the run says so
    Given its pull request is open
    When a repository's jobs run with the passes "all"
    Then it ran "security-make security updates"
    And the second half of the updates is told that the first waited

  Scenario Outline: Both halves of a pass share the seal minted just before it
    When a repository's jobs run with the passes "<passes>"
    Then both halves of "<pass>" have the seal that "<job>" minted

    Examples:
      | passes  | pass     | job      |
      | all     | security | open     |
      | all     | updates  | security |
      | updates | updates  | open     |

  # --- Updated code never meets the App's key ---------------------------------------------

  Scenario: The commits are made where the key is not, and pushed where no updated code runs
    When I parse the workflow "nightly.yml"
    Then the job that runs updated code names no key, and may only read
    And the job that holds the key restores no cache and runs no updated code
    And what the key's job mints for the next is its last step, and no step of it is given that

  Scenario: One repository's slow CI holds no other's
    When I parse the workflow "nightly.yml"
    Then each repository's jobs wait for its own alone

  Scenario Outline: What is handed over is refused when it <how>
    Given pubrules nightly makes the commits "pins"
    And what is handed over <how>
    When the update script runs
    Then it fails before it pushes, and the log says "<says>"

    Examples:
      | how                            | says                                                                 |
      | names another branch           | the commits handed over are for other branches than the ones asked for |
      | has a commit more than it says | the commits handed over are not the ones named, on main              |
      | is not on main                 | the commits handed over are not the ones named, on main              |
      | has something else for a tree  | what was handed over can't be read                                   |
      | is nothing                     | no commits were handed over                                          |

  Scenario: A workflow older than its scripts says which pin to move
    Given the workflow hands nothing over, since it is older than the scripts
    When the update script runs
    Then it fails before it pushes, and the log says "move the caller's pin of pubfleet's nightly.yml to that release"

  Scenario: Whether it merges, and its label, come from main and not from what was handed over
    Given pubrules nightly makes the commits "pins"
    And what is handed over says in its own files that it merges by itself and has a label
    When the update script runs
    Then no pull request is labelled
    And no pull request is queued
    And the message says "this repository releases no package: merge it when you are ready"

  Scenario: The job that makes the commits gets a token that only reads, and only it can read it
    Given the App's key is given
    When the key's job mints for the pass "security"
    Then the next job gets a token for "o/r" alone, with "contents: read", and nobody else can read it

  Scenario: Nothing is minted for the updates while the security pull request is open
    Given the App's key is given
    And the security pull request #5 has been open for 1 nights
    When the key's job mints for the pass "updates"
    Then it says that the bumps wait, and hands on no token

  Scenario: Nothing is minted where GitHub's debug log would show it
    Given the App's key is given
    And GitHub's debug log is on
    When the key's job mints for the pass "updates"
    Then it mints nothing, and says why

  Scenario Outline: The passes are checked before any repository is touched
    When the passes check runs with the passes "<passes>" and floors "<floors>"
    Then the check <outcome>

    Examples:
      | passes   | floors | outcome                                              |
      | all      |        | passes                                               |
      | updates  |        | passes                                               |
      | security | {}     | passes                                               |
      | security |        | fails saying "passes security needs the floors input" |
      | nightly  | {}     | fails saying "passes must be all, security or updates" |

  Scenario: Run by hand or called, the passes default to all, and cycles skip a security run
    When I parse the workflow "nightly.yml"
    Then the input "passes" defaults to "all" by hand and when called
    And the cycles job is skipped when the passes are "security"


  # --- The floors on top of the bumps ------------------------------------------------

  Scenario: The bumps carry the floors on top, so a repository on an old pubrules gets both in one pull request
    Given pubrules nightly makes the commits "pins"
    And pubrules floors apply raises a copy, reporting "serde_json 1.0.140 -> 1.0.157 in Cargo.lock (RUSTSEC-2026-0649)"
    And the repository releases a package with pubrel
    And CI fails below the floor
    When the update script runs
    Then the branch "pubrules-nightly" carries the commits "pins, Advisory floors" on main
    And the floors commit carries a "security" change row
    And the nightly pull request's body lists "serde_json 1.0.140 -> 1.0.157 in Cargo.lock (RUSTSEC-2026-0649)" under "Advisory floors"
    And the message says "updates are green (pins floors)"

  Scenario: The bumps carry no repair on trial, since they merge by themselves
    Given pubrules nightly makes the commits "pins"
    And pubrules floors apply raises a copy, reporting "serde_json 1.0.140 -> 1.0.157 in Cargo.lock (RUSTSEC-2026-0649)"
    When the update script runs
    Then the floors were raised with no repair on trial

  Scenario: When the dependency updates fail CI, the pins go alone with the floors
    Given pubrules nightly makes the commits "pins deps"
    And pubrules floors apply raises a copy, reporting "serde_json 1.0.140 -> 1.0.157 in Cargo.lock (RUSTSEC-2026-0649)"
    And CI fails with the dependency updates
    And CI fails below the floor
    When the update script runs
    Then the branch "pubrules-nightly" carries the commits "pins, Advisory floors" on main
    And the message says "updates are green with the pub* pins alone"
    And the edited body lists "serde_json 1.0.140 -> 1.0.157 in Cargo.lock (RUSTSEC-2026-0649)" under "Advisory floors" once

  Scenario: A night with nothing to update applies no floors
    Given pubrules nightly has nothing to update
    And pubrules floors apply raises a copy, reporting "serde_json 1.0.140 -> 1.0.157 in Cargo.lock (RUSTSEC-2026-0649)"
    When the update script runs
    Then no floors are applied and no pull request is made

  # --- A green pull request is handed on: queued, and labelled for its release ----------

  Scenario: A green nightly pull request is queued, pinned to the commit CI passed
    Given pubrules nightly makes the commits "pins"
    And the repository releases a package
    When the update script runs
    Then the pull request #7 is queued in main's merge queue at the head of "pubrules-nightly"
    And no pull request is labelled
    And the message says "updates are green (pins), merged"

  Scenario: Where the repository releases its package by label, the pull request is labelled for that release
    Given pubrules nightly makes the commits "pins"
    And pubrules floors apply raises a copy, reporting "serde_json 1.0.140 -> 1.0.157 in Cargo.lock (RUSTSEC-2026-0649)"
    And the repository releases a package with pubrel
    And the repository releases "pubrel" by label
    And CI fails below the floor
    When the update script runs
    Then the pull request #7 is labelled "release-pubrel"
    And the pull request #7 is queued in main's merge queue at the head of "pubrules-nightly"
    And the message says "labelled release-pubrel, merged: approve its release when asked"

  Scenario: A pull request that carries no change row gets no release label
    Given pubrules nightly makes the commits "pins"
    And the repository releases "pubrel" by label
    When the update script runs
    Then no pull request is labelled
    And the pull request #7 is queued in main's merge queue at the head of "pubrules-nightly"

  Scenario: A repository that releases no package, such as a service, has its pull request left for a person
    Given pubrules nightly makes the commits "pins"
    When the update script runs
    Then no pull request is queued
    And no pull request is labelled
    And the message says "this repository releases no package: merge it when you are ready"

  Scenario: A repository that releases a package but deploys on merge has its pull request left for a person
    Given pubrules nightly makes the commits "pins"
    And the repository releases a package and deploys on merge
    When the update script runs
    Then no pull request is queued
    And the message says "this repository deploys on merge: merge it when you are ready"

  Scenario: A deploying repository the state marks to queue has its pull request queued
    Given pubrules nightly makes the commits "pins"
    And the repository releases a package and deploys on merge
    And the state marks the repository to queue
    When the update script runs
    Then the pull request #7 is queued in main's merge queue at the head of "pubrules-nightly"
    And the message says "updates are green (pins), merged"

  Scenario Outline: Where a merge applies Terraform, a person merges it until the state turns that on
    Given pubrules nightly makes the commits "pins"
    And the repository releases a package
    And the state marks the repository to queue
    And merging in the repository applies Terraform, with the state's automerge block "<block>"
    When the update script runs
    Then no pull request is queued
    And the message says "merging here applies Terraform, which is left to a person for now: merge it when you are ready"

    Examples:
      | block                |
      | {}                   |
      | {"terraform": false} |

  Scenario: Once the state turns it on, a pull request whose merge applies Terraform is queued as any other
    Given pubrules nightly makes the commits "pins"
    And the state marks the repository to queue
    And merging in the repository applies Terraform, with the state's automerge block "{"terraform": true}"
    When the update script runs
    Then the pull request #7 is queued in main's merge queue at the head of "pubrules-nightly"

  Scenario: Where it can't be told, a person merges
    Given pubrules nightly makes the commits "pins"
    And the repository releases a package
    And pubfleet can't say what merges by itself
    When the update script runs
    Then no pull request is queued
    And the message says "whether it merges by itself could not be told: merge it when you are ready"

  Scenario: Where main has no merge queue, the pull request is left for a person
    Given pubrules nightly makes the commits "pins"
    And the repository releases a package
    And main has no merge queue
    When the update script runs
    Then no pull request is queued
    And no pull request is merged
    And the message says "main has no merge queue: merge it when you are ready"

  Scenario: A queue GitHub refuses leaves the pull request for a person, with a warning
    Given pubrules nightly makes the commits "pins"
    And the repository releases a package
    And GitHub refuses to queue the pull request
    When the update script runs
    Then it succeeds with the warning "o/r: #7 could not be queued"
    And the message says "not queued, GitHub refused (a rule is unmet or the token ran out): merge it when you are ready"

  Scenario: The pins that go alone are queued at the pins' commit
    Given pubrules nightly makes the commits "pins deps"
    And the repository releases a package
    And CI fails with the dependency updates
    When the update script runs
    Then the pull request #7 is queued in main's merge queue at the head of "pubrules-nightly"
    And the message says "updates are green with the pub* pins alone"

  Scenario: A green security pull request is queued and labelled for its security release
    Given pubrules floors apply raises a copy, reporting "serde_json 1.0.140 -> 1.0.157 in Cargo.lock (RUSTSEC-2026-0649)"
    And the repository releases a package with pubrel
    And the repository releases "pubrel" by label
    When the security pass runs
    Then the pull request #7 is labelled "release-pubrel"
    And the pull request #7 is queued in main's merge queue at the head of "pubrules-security"
    And the message says "advisory floors are green, labelled release-pubrel, merged: approve its release when asked"

  Scenario: A service the state marks is merged too, though it releases no package
    Given pubrules nightly makes the commits "pins"
    And the repository is a service
    And the state marks the repository to queue
    When the update script runs
    Then the pull request #7 is queued in main's merge queue at the head of "pubrules-nightly"
    And the run remembers the merge, for the deploy

  Scenario: Where main has no merge queue, a marked repository's pull request is merged at the commit CI passed
    Given pubrules nightly makes the commits "pins"
    And the repository is a service
    And the state marks the repository to queue
    And main has no merge queue
    When the update script runs
    Then no pull request is queued
    And the pull request #7 is merged at the head of "pubrules-nightly"
    And the run remembers the merge, for the deploy

  Scenario: A merge GitHub refuses leaves the pull request for a person, with a warning
    Given pubrules nightly makes the commits "pins"
    And the state marks the repository to queue
    And main has no merge queue
    And GitHub refuses to merge the pull request
    When the update script runs
    Then it succeeds with the warning "o/r: #7 could not be merged"
    And the message says "person: updates are green (pins), not merged, GitHub refused (main moved, a rule is unmet or the token ran out): merge it when you are ready"

  Scenario: A pass that waits over an hour for CI queues the pull request with a token minted since
    Given pubrules nightly makes the commits "pins"
    And the repository releases a package
    And the App's key is given
    And CI takes 100 minutes
    When the update script runs
    Then the pull request #7 is queued in main's merge queue at the head of "pubrules-nightly"
    And every call after the first hour is made with a token less than an hour old
    And each new token is for "o/r" alone, with "contents: write, pull_requests: write, workflows: write, actions: read"

  Scenario: A short pass mints no token
    Given pubrules nightly makes the commits "pins"
    And the App's key is given
    And CI takes 10 minutes
    When the update script runs
    Then it mints no token

  Scenario: A token that can't be minted is warned of, and the pass goes on
    Given pubrules nightly makes the commits "pins"
    And the App's key is given
    And CI takes 40 minutes
    And GitHub mints no token
    When the update script runs
    Then it succeeds with the warning "o/r: no new token for the App; going on with the one that expires"

  Scenario: A deploy watched for over an hour is watched with a token minted since, that only reads
    Given the repository is a service
    And the nightly merged
    And the App's key is given
    And the deploy never ends
    When the deploys are watched
    Then every call after the first hour is made with a token less than an hour old
    And each new token is for "o/r" alone, with "contents: read, actions: read"

  Scenario Outline: A pull request the merge queue does not merge is left for a person
    Given pubrules nightly makes the commits "pins"
    And the repository releases a package
    And the merge queue answers "<look>"
    When the update script runs
    Then the message says "person: updates are green (pins), <said>"
    And the run remembers no merge

    Examples:
      | look       | said                                                           |
      | OPEN false | not merged (the merge queue dropped it): look at its checks    |
      | OPEN true  | queued to merge; if it merges later, its deploy is not watched |

  Scenario: An open pull request that already carries tonight's updates is merged once it is green
    Given pubrules nightly makes the commits "pins"
    And the repository releases a package
    And last night's update left #7 open with the same updates
    When the update script runs
    Then the pull request #7 is queued in main's merge queue at the head of "pubrules-nightly"
    And the message says "updates were open and green, merged"

  Scenario Outline: No merge waits for the report <name>, which is <report>
    Given pubrules nightly makes the commits "pins"
    And the repository releases a package
    And <open>
    And the report "<name>" on every commit is <report>
    When the update script runs
    Then the pull request #7 is queued in main's merge queue at the head of "pubrules-nightly"

    Examples:
      | name         | report                 | open                                                     |
      | third-party  | in_progress            | the state marks the repository to queue                  |
      | third-party  | completed with failure | the state marks the repository to queue                  |
      | third-party  | in_progress            | last night's update left #7 open with the same updates   |
      | third-party  | completed with failure | last night's update left #7 open with the same updates   |
      | change-notes | completed with failure | the state marks the repository to queue                  |

  Scenario: One that is not green is left alone, and said to fail still
    Given pubrules nightly makes the commits "pins"
    And the repository releases a package
    And last night's update left #7 open with the same updates
    And CI fails on every commit
    And its causes are "nightly/tests"
    When the update script runs
    Then no pull request is queued
    And the message says "failed: updates still fail: u-failure"
    And what is told carries the cause "nightly/tests" for ""

  Scenario: One whose jobs wait for a runner is said by its cause alone
    Given pubrules nightly makes the commits "pins"
    And the repository releases a package
    And last night's update left #7 open with the same updates
    And CI never ends
    And its causes are "nightly/no-runner"
    When the update script runs
    Then the message says "person: updates are open"
    And the line says only its cause

  Scenario: Where no job began, the pins alone are not tried
    Given pubrules nightly makes the commits "pins deps"
    And CI fails
    And its causes are "nightly/no-job"
    When the update script runs
    Then the message says "failed: updates fail: u-failure"
    And the line says only its cause

  Scenario: A check that fails where there is no set of versions keeps its own line too
    Given pubrules nightly makes the commits "pins"
    And CI fails
    And its causes are "nightly/no-versions"
    When the update script runs
    Then the message says "failed: updates fail: u-failure"
    And the line says more than its causes

  Scenario: What pubrules found is kept where the real commands read it, from the repository's folder
    When the update job's first step runs, and pubrules writes its result
    Then pubfleet names "nightly/no-versions" from it in the repository's folder
    And pubrules, with nothing to update there, writes that it found no such file

  Scenario: A failed test keeps its own line, beside its cause
    Given pubrules nightly makes the commits "pins"
    And CI fails
    And its causes are "nightly/tests, nightly/no-job"
    When the update script runs
    Then the message says "failed: updates fail: u-failure"
    And the line says more than its causes

  Scenario: The causes of what was dropped don't go with the pins that merge
    Given pubrules nightly makes the commits "pins deps"
    And CI fails with the dependency updates
    And its causes are "nightly/tests"
    When the update script runs
    Then the message says "updates are green with the pub* pins alone"
    And no cause is told

  Scenario Outline: A lock without a set of versions is told when <when>
    Given <when>
    And pubrules found no set of versions
    When the update script runs
    Then the message says "<says>"
    And what is told carries the cause "nightly/no-versions" for ""

    Examples:
      | when                                     | says                    |
      | pubrules nightly has nothing to update   | person: nothing to update |
      | pubrules nightly makes the commits "pins" | updates are green (pins)  |

  Scenario: Open and green security floors are merged, and the bumps follow in the same run
    Given pubrules floors apply raises a copy, reporting "serde_json 1.0.140 -> 1.0.157 in Cargo.lock (RUSTSEC-2026-0649)"
    And last night's security pass opened #7 with the same floors
    And the state marks the repository to queue
    When the security pass runs
    Then the pull request #7 is queued in main's merge queue at the head of "pubrules-security"
    And the message says "advisory floors were open and green, merged"

  Scenario: The bumps start from main as the security pass left it
    Given pubrules nightly makes the commits "pins"
    And main moved after the clone
    When the update script runs
    Then the branch "pubrules-nightly" carries the commits "pins" on main

  # --- After a merge: the deploy ---------------------------------------------------------

  Scenario: A deploy that passes after the merge is said in the summary
    Given the repository is a service
    And the nightly merged
    When the deploys are watched
    Then it passes and the summary says "passed: ci, deploy"
    And nothing is told of the repository

  Scenario: A deploy that fails after the merge fails the job and is told
    Given the repository is a service
    And the nightly merged
    And the deploy fails
    And its causes are "nightly/unknown"
    When the deploys are watched
    Then it fails and the message says "failed: deploy u-deploy. Nothing was rolled back"
    And what is told carries the cause "nightly/unknown" for ""

  Scenario: An image built ahead that fails is only noted when the deploy passed
    Given the repository is a service
    And the nightly merged
    And the image built ahead failed
    When the deploys are watched
    Then it passes and the summary says "the image built ahead failed, and the deploy built its own: u-image"
    And nothing is told of the repository

  Scenario: An image built ahead that fails is told with a deploy that fails
    Given the repository is a service
    And the nightly merged
    And the image built ahead failed
    And the deploy fails
    When the deploys are watched
    Then it fails and the message says "failed: deploy u-deploy, image u-image. Nothing was rolled back"

  Scenario: Runs that never end are told
    Given the repository is a service
    And the nightly merged
    And the deploy never ends
    When the deploys are watched
    Then it fails and the message says "had not ended after 90 minutes"

  # --- The night's look at the images ----------------------------------------------------

  Scenario Outline: What the look at the images left for a person is in the message: <what>
    Given the repository has its images patched, and the last run <hours> hours ago was "<ended>"
    And its report has "<state>" of "app": "<text>"
    When the night asks for it
    Then it tells "<told>": "<says>"

    Examples:
      | what                    | hours | ended   | state  | text            | told   | says |
      | a patch failed          | 1     | failure | failed | it failed       | failed | the image of app: it failed https://github.com/o/r/actions/runs/5 |
      | a fix waits             | 1     | success | waits  | a fix waits     | person | the image of app: a fix waits https://github.com/o/r/actions/runs/5 |
      | a line with a link      | 1     | success | waits  | see <https://e.org or *this*> | person | the image of app: see  https e.org or  this   https://github.com/o/r/actions/runs/5 |
      | it failed before that   | 1     | failure | none   |                 | failed | the look at its images for security fixes failed: https://github.com/o/r/actions/runs/9 |
      | it has not ended        | 1     | running | none   |                 | failed | the look at its images for security fixes had not ended: https://github.com/o/r/actions/runs/9 |
      | it has not come         | 48    | success | none   |                 | failed | its images were last looked at for security fixes on |
      | nothing ever started it | 1     | never   | none   |                 | failed | its images are never looked at for security fixes |
      | the report is another's | 1     | success | other  | x               | failed | what last night's look at its images found could not be read |

  Scenario: Nothing is said where all is well
    Given the repository has its images patched, and the last run 1 hours ago was "success"
    And its report has "none" of "app": ""
    When the night asks for it
    Then it tells nothing

  Scenario: Nothing is asked of a repository without a patch.yml
    When the night asks for it
    Then it tells nothing
    And it asks GitHub nothing

  Scenario Outline: A job that stopped without saying why gets its line, whatever its images left: <what>
    Given the job told "<state>" of its <of>
    When the job's last step runs after a "failure"
    Then the message's lines are <lines>

    Examples:
      | what                       | state  | of     | lines |
      | a patched image failed too | failed | images | "the image of app failed" and "its job stopped; the log says why" |
      | it had said why            | failed | update | "the update failed" |

  Scenario: The look at the images is asked for before the deploys are waited for, and fails nothing
    When I parse the workflow "nightly.yml"
    Then patches.sh runs after in-step.sh and before deploys.sh, and not in a security pass

  Scenario Outline: With no merge, or no deploy, nothing is waited for
    Given <first>
    And <second>
    When the deploys are watched
    Then it asks GitHub nothing

    Examples:
      | first                           | second                       |
      | the repository is a service     | the nightly merged nothing   |
      | the repository releases a package | the nightly merged         |

  # --- One message -------------------------------------------------------------------------

  Scenario: The run ends with one message, what needs a person first
    Given the jobs told:
      | repo | state  | text                                                          | pr |
      | o/a  | merged | updates are green (pins), merged                              | 1  |
      | o/a  | merged | advisory floors are green, merged                             | 2  |
      | o/b  | failed | updates fail: u                                               | 3  |
      | o/c  | person | updates are green (pins), main has no merge queue             | 4  |
      | o/d  | merged | labelled release-d, merged: approve its release when asked    | 5  |
      | o/e  |        |                                                               |    |
    And the job of "o/f" left nothing
    When the message is written
    Then it reads:
      """
      *Nightly*: 2 merged, 1 for you, 2 failed, 1 with nothing new. <https://run|The run>
      *Failed*
      • b <https://github.com/o/b/pull/3|#3>: updates fail: u
      • f: its job did not run to the end
      *For you*
      • c <https://github.com/o/c/pull/4|#4>: updates are green (pins), main has no merge queue
      *Merged, with a release to approve*
      • d <https://github.com/o/d/pull/5|#5>: labelled release-d, merged: approve its release when asked
      *Merged*: a <https://github.com/o/a/pull/1|#1>, a <https://github.com/o/a/pull/2|#2>
      """

  Scenario: One cause in several repositories is one line, with a warning sign from its seventh day
    Given the jobs told:
      | repo | state  | text                              | pr |
      | o/a  | failed | advisory floors fail: u           | 1  |
      | o/b  | failed | advisory floors fail: u           | 2  |
      | o/c  | failed | updates fail: u                   | 3  |
      | o/d  | person | advisory floors left, no pull request |    |
      | o/e  | person | a repair on trial: merge it when you are ready | 5 |
    And the line of "o/a" says "tar" is left for "floors/unknown", "what holds it is not known", open for 8 days
    And the line of "o/b" says "tar" is left for "floors/unknown", "what holds it is not known", open for 1 days
    And the line of "o/d" says only that "uuid" is left for "floors/newer-major", "its fix is only in a newer major", open for 2 days
    And the line of "o/e" says "uuid" is left for "floors/newer-major", "its fix is only in a newer major", open for 1 days
    When the message is written
    Then it reads:
      """
      *Nightly*: 0 merged, 2 for you, 3 failed, 0 with nothing new. <https://run|The run>
      *Failed*
      • a <https://github.com/o/a/pull/1|#1>: advisory floors fail: u
      • b <https://github.com/o/b/pull/2|#2>: advisory floors fail: u
      • c <https://github.com/o/c/pull/3|#3>: updates fail: u
      *Held below an advisory floor*
      • uuid: its fix is only in a newer major, in 2 repositories since 2026-12-28: d, e <https://github.com/o/e/pull/5|#5>
      • :warning: tar: what holds it is not known, in 2 repositories since 2026-12-22: a <https://github.com/o/a/pull/1|#1>, b <https://github.com/o/b/pull/2|#2>
      *For you*
      • e <https://github.com/o/e/pull/5|#5>: a repair on trial: merge it when you are ready
      """

  Scenario: A cause that is not text costs the message that cause alone
    Given the jobs told:
      | repo | state  | text            | pr |
      | o/a  | failed | updates fail: u | 1  |
    And the line of "o/a" has the cause 7, and one that is no cause at all
    When the message is written
    Then it reads:
      """
      *Nightly*: 0 merged, 0 for you, 1 failed, 0 with nothing new. <https://run|The run>
      *Failed*
      • a <https://github.com/o/a/pull/1|#1>: updates fail: u
      """

  Scenario: Why updates failed is one line for each cause, and what has no name keeps its own alone
    Given the jobs told:
      | repo | state  | text                                 | pr |
      | o/a  | failed | updates fail: u                      | 1  |
      | o/b  | failed | updates fail: u                      | 2  |
      | o/c  | failed | its job stopped; the log says why    |    |
    And the line of "o/a" says only its cause "nightly/no-job", "GitHub did not start the job"
    And the line of "o/b" says only its cause "nightly/no-job", "GitHub did not start the job"
    And the line of "o/c" says its cause "nightly/unknown", "what failed has no name yet"
    When the message is written
    Then it reads:
      """
      *Nightly*: 0 merged, 0 for you, 3 failed, 0 with nothing new. <https://run|The run>
      *Failed*
      • c: its job stopped; the log says why
      *Why updates failed*
      • GitHub did not start the job, in 2 repositories: a <https://github.com/o/a/pull/1|#1>, b <https://github.com/o/b/pull/2|#2>
      """

  Scenario: A copy without a pull request is held since the day its floor was added
    Given the jobs told:
      | repo | state  | text                                  | pr |
      | o/d  | person | advisory floors left, no pull request |    |
    And the line of "o/d" says only that "uuid" is left for "floors/newer-major", "its fix is only in a newer major", with no pull request and a floor 9 days old
    When the message is written
    Then it reads:
      """
      *Nightly*: 0 merged, 1 for you, 0 failed, 0 with nothing new. <https://run|The run>
      *Held below an advisory floor*
      • :warning: uuid: its fix is only in a newer major, in 1 repository since 2026-12-21: d
      """

  Scenario: A day that is none leaves the date out, and the message is sent
    Given the jobs told:
      | repo | state  | text                                  | pr |
      | o/d  | person | advisory floors left, no pull request |    |
    And the line of "o/d" says only that "uuid" is left for "floors/newer-major", "its fix is only in a newer major", with no pull request and a floor 9 days old
    And the job of "o/d" says the floor was added "soon"
    When the message is written
    Then it reads:
      """
      *Nightly*: 0 merged, 1 for you, 0 failed, 0 with nothing new. <https://run|The run>
      *Held below an advisory floor*
      • uuid: its fix is only in a newer major, in 1 repository: d
      """

  Scenario: The outside packages are counted once however many repositories take them, and those to look at are named
    Given the jobs told:
      | repo | state  | text                             | pr |
      | o/a  | merged | updates are green (pins), merged | 1  |
      | o/b  | merged | updates are green (pins), merged | 2  |
      | o/c  | merged | updates are green (pins), merged | 3  |
    And the reports on outside packages say:
      | repo | pr | run | version       | what     |
      | o/a  | 1  | 11  | undici 7.1.0  | look     |
      | o/b  | 2  | 12  | undici 7.1.0  | look     |
      | o/b  | 2  | 12  | semver 7.8.1  | new      |
      | o/a  | 1  | 11  | semver 7.8.1  | new      |
      | o/b  | 2  | 12  | tokio 1.60.0  | unread   |
      | o/c  | 3  | 13  |               | failed   |
    When the message is written
    Then it reads:
      """
      *Nightly*: 3 merged, 0 for you, 0 failed, 0 with nothing new. <https://run|The run>
      *Outside packages*: 3 new versions, 1 to look at, 1 not read
      • `undici 7.1.0`: a <https://github.com/o/a/actions/runs/11|#1>, b <https://github.com/o/b/actions/runs/12|#2>
      *Reports on outside packages that failed*: c <https://github.com/o/c/actions/runs/13|#3>
      *Merged*: a <https://github.com/o/a/pull/1|#1>, b <https://github.com/o/b/pull/2|#2>, c <https://github.com/o/c/pull/3|#3>
      """

  Scenario: Each reason why there is no report is a line of its own, once for all its repositories
    Given the jobs told:
      | repo | state  | text                             | pr |
      | o/a  | merged | updates are green (pins), merged | 1  |
    And the reports on outside packages say:
      | repo | pr | run | version | what       |
      | o/a  | 1  |     |         | pending    |
      | o/b  | 2  | 12  |         | pending    |
      | o/c  | 3  | 13  |         | failed     |
      | o/d  | 4  | 14  |         | unstarted  |
      | o/e  | 5  | 15  |         | unstarted  |
      | o/f  | 6  |     |         | unreadable |
    When the message is written
    Then the message has the lines:
      """
      *Reports on outside packages not ready when the night ended*: a <https://github.com/o/a/pull/1|#1>, b <https://github.com/o/b/actions/runs/12|#2>
      *Reports on outside packages that failed*: c <https://github.com/o/c/actions/runs/13|#3>
      *No report on outside packages, because GitHub started no machine for it*: d <https://github.com/o/d/actions/runs/14|#4>, e <https://github.com/o/e/actions/runs/15|#5>
      *Reports on outside packages that could not be read*: f <https://github.com/o/f/pull/6|#6>
      """

  Scenario: A version in many repositories links to five, and many versions to look at are cut at ten
    Given 30 versions to look at, each in 7 repositories
    When the message is written
    Then the message has 10 versions of outside packages, each with 5 links "and 2 more"
    And the message ends its outside packages with "• and 20 more, in the reports"

  Scenario: Reports longer than a command line takes still make a message
    Given 3000 versions to look at, each in 7 repositories
    When the message is written
    Then the message ends its outside packages with "• and 2990 more, in the reports"

  Scenario: Reports that can't be read take nothing else out of the message
    Given the jobs told:
      | repo | state  | text                             | pr |
      | o/a  | merged | updates are green (pins), merged | 1  |
    And the reports on outside packages of "o/a" are cut short
    When the message is written
    Then it reads:
      """
      *Nightly*: 1 merged, 0 for you, 0 failed, 0 with nothing new. <https://run|The run>
      *Outside packages*: what the reports say could not be read.
      *Merged*: a <https://github.com/o/a/pull/1|#1>
      """

  Scenario: The reports are gathered by a step that can fail nothing and may only read
    When I parse the workflow "nightly.yml"
    Then the reports step runs after the updates and before the deploys, and fails nothing
    And the reports step's token may read and nothing else

  Scenario: The issues job may write issues in the state repository, and nothing else
    When I parse the workflow "nightly.yml"
    Then the issues job's token is for the issues input's repository, with issues write alone
    And the issues job clones no governed repository, and without the permission only warns

  Scenario: A dependency cycle is in the message
    Given the jobs told:
      | repo | state | text | pr |
      | o/e  |       |      |    |
    And the cycles job failed
    When the message is written
    Then it reads:
      """
      *Nightly*: 0 merged, 0 for you, 0 failed, 1 with nothing new. <https://run|The run>
      *Dependency cycles*: the check failed; its job says which.
      """

  Scenario: Only the message job talks to Slack, and it gives the message to a caller too
    When I parse the workflow "nightly.yml"
    Then only the message job has the Slack secrets
    And the message is an output for the caller
    And without the Slack secrets nothing is sent
