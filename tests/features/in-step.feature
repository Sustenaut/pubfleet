Feature: Each open pull request is brought in step with the versions main moves to
  The nightly moves versions in lines that open pull requests have moved too, or that stand
  beside one they added. Each night main is merged into every open pull request's branch, and
  what conflicts in versions alone is settled: main's versions, the branch's own additions,
  and the newer of two. Anything else is left for its author.

  # --- One branch: pubfleet in-step ------------------------------------------------------

  Scenario: A branch that conflicts with nothing gets main as one merge commit
    Given main and the branch had the file "tests/requirements.txt" as "one==1.0.0"
    And the branch adds the file "feature.txt"
    And the nightly makes it "one==1.1.0" on main
    When the branch is brought in step
    Then it is "stepped", with no file settled
    And the branch is one merge of main ahead, and lacks nothing of it
    And "tests/requirements.txt" is "one==1.1.0"

  Scenario: Main's other commits alone are no reason to touch a branch
    Given main and the branch had the file "tests/requirements.txt" as "one==1.0.0"
    And the branch adds the file "feature.txt"
    And a person makes it "one==1.1.0" on main
    When the branch is brought in step
    Then it is "nothing", with no file settled
    And the branch is as it was

  Scenario: A branch brought in step is no reason for another merge elsewhere
    Given main and the branch had the file "tests/requirements.txt" as "one==1.0.0"
    And the branch adds the file "feature.txt"
    And another branch brought in step is merged to main
    When the branch is brought in step
    Then it is "nothing", with no file settled

  Scenario Outline: In <file>, <case>
    Given main and the branch had the file "<file>" as "<base>"
    And the branch makes it "<branch>"
    And the nightly makes it "<main>" on main
    When the branch is brought in step
    Then it is "stepped", with "<file>" settled
    And "<file>" is "<settled>"

    Examples:
      | case                                                | file                   | base                                   | branch                                     | main                                   | settled                                    |
      | a line added beside the one that moved stays        | tests/requirements.txt | one==1.0.0                             | one==1.0.0 ⏎ two==3.0.0                    | one==1.1.0                             | one==1.1.0 ⏎ two==3.0.0                    |
      | the newer version stays, main's                     | requirements.in        | one==1.0.0                             | one==1.1.0                                 | one==1.10.0                            | one==1.10.0                                |
      | the newer version stays, the branch's               | requirements.in        | one==1.0.0                             | one==1.10.0                                | one==1.9.0                             | one==1.10.0                                |
      | each of two lines keeps its newer one               | tests/requirements.txt | one==1.0.0 ⏎ two==1.0.0                | one==1.2.0 ⏎ two==1.0.0                    | one==1.1.0 ⏎ two==1.1.0                | one==1.2.0 ⏎ two==1.1.0                    |
      | extras the branch asks for stay                     | tests/requirements.txt | one==1.0.0                             | one[more]==1.0.0                           | one==1.1.0                             | one[more]==1.1.0                           |
      | each bound of a range keeps its newer one           | requirements.in        | one>=1.0.0,<2.0.0                      | one>=1.1.0,<2.0.0                          | one>=1.0.0,<3.0.0                      | one>=1.1.0,<3.0.0                          |
      | a package added on the same line stays              | pyproject.toml         | needs = ["one>=1.0.0"]                 | needs = ["one>=1.0.0", "two>=2.0.0"]       | needs = ["one>=1.1.0"]                 | needs = ["one>=1.1.0", "two>=2.0.0"]       |
      | a pinned workflow's commit goes with its version    | .github/workflows/w.yml | uses: o/w@{a} # v1.0.0                | uses: o/w@{b} # v1.1.0                     | uses: o/w@{c} # v1.2.0                 | uses: o/w@{c} # v1.2.0                     |
      | a wheel's sum goes with its version                 | tests/requirements.txt | one @ h/one-1.0.0.whl#sha256={A}       | one @ h/one-1.2.0.whl#sha256={B}           | one @ h/one-1.1.0.whl#sha256={C}       | one @ h/one-1.2.0.whl#sha256={B}           |
      | a sum on the next line goes with its version        | pubrules.json          | {"w": "1.0.0", ⏎ "s": "{A}"}           | {"w": "1.1.0", ⏎ "s": "{B}"}               | {"w": "1.2.0", ⏎ "s": "{C}"}           | {"w": "1.2.0", ⏎ "s": "{C}"}               |
      | what both wrote anew, versions apart, is one        | pubrules.json          | {"w": "1.0.0"}                         | {"w": ⏎ "1.1.0"}                           | {"w": ⏎ "1.2.0"}                       | {"w": ⏎ "1.2.0"}                           |
      | a major version's commit goes with it               | .github/workflows/w.yml | uses: o/w@{a} # v1.0.0                | uses: o/w@{b} # v1.1.0                     | uses: o/w@{c} # v2.0.0                 | uses: o/w@{c} # v2.0.0                     |
      | a version only the branch took back stays so        | requirements.in        | one==2.0.0 ⏎ two==1.0.0                | one==1.9.0 ⏎ two==1.0.0                    | one==2.0.0 ⏎ two==1.1.0                | one==1.9.0 ⏎ two==1.1.0                    |
      | a version the branch's own change stands beside     | .github/workflows/w.yml | if: a ⏎ uses: o/w@{a} # v1.0.0        | if: b ⏎ uses: o/w@{a} # v1.0.0             | if: a ⏎ uses: o/w@{c} # v1.2.0         | if: b ⏎ uses: o/w@{c} # v1.2.0             |

  Scenario Outline: It is left for its author where <case>
    Given main and the branch had the file "<file>" as "<base>"
    And the branch makes it "<branch>"
    And the nightly makes it "<main>" on main
    When the branch is brought in step
    Then it is "conflict", with "<file>" named
    And the branch is as it was

    Examples:
      | case                                     | file                   | base                        | branch                      | main                        |
      | the file carries no dependencies         | src/one.py             | x = 1.0                     | x = 1.1                     | x = 1.2                     |
      | both sides changed more than versions    | tests/requirements.txt | one==1.0.0                  | two==1.0.0                  | three==1.0.0                |
      | more changed right beside the version    | requirements.in        | one>=1.0.0                  | one>=1.2.0                  | one>=1.1.0,!=1.1.5          |
      | only the sums differ                     | tests/requirements.txt | one-1.0.0#sha256={A}        | one-1.0.0#sha256={B}        | one-1.0.0#sha256={C}        |
      | the branch took a version back           | tests/requirements.txt | one==2.0.0                  | one==1.9.0                  | one==2.1.0                  |
      | main took a version back                 | tests/requirements.txt | one==2.0.0                  | one==2.1.0                  | one==1.9.0                  |
      | a line both wrote anew takes one back    | pubrules.json          | {"w": "2.0.0"}              | {"w": ⏎ "1.9.0"}            | {"w": ⏎ "2.1.0"}            |
      | a lock's package went to a pre-release   | requirements.lock      | one==2.0.0                  | one==2.0.0rc1               | one==2.1.0                  |
      | a commit's version can't be told         | .github/workflows/w.yml | uses: o/a@{a} # v1.0.0 ⏎ uses: o/b@{a} # v7 | uses: o/a@{b} # v1.0.1 ⏎ uses: o/b@{b} # v7 | uses: o/a@{c} # v1.0.2 ⏎ uses: o/b@{c} # v7 |
      | a version's commit differs               | .github/workflows/w.yml | uses: o/a@{a} # v1.0.0 ⏎ uses: o/b@{a} # v3.0.0 | uses: o/a@{b} # v1.0.1 ⏎ uses: o/b@{b} # v3.0.1 | uses: o/a@{c} # v1.0.2 ⏎ uses: o/b@{c} # v3.0.1 |
      | what it settles can't be read any more   | pyproject.toml         | a = "1.0.0"                 | a = "1.0.0" ⏎ b             | a = "1.1.0"                 |
      | a lock has a line it does not know       | requirements.lock      | one==1.0.0 ⏎ -i x           | one==1.1.0 ⏎ -i x           | one==1.2.0 ⏎ -i x           |
      | a lock names a package twice             | requirements.lock      | one==1.0.0 ⏎ one==1.1.0     | one==1.0.0 ⏎ one==1.2.0     | one==1.0.0 ⏎ one==1.3.0     |
      | an npm lock is written another way       | package-lock.json      | {"a": "1.0.0"}              | {"a": "1.1.0"}              | {"a": "1.2.0"}              |

  Scenario: One the branch took out and the nightly moved is left for its author
    Given main and the branch had the file "tests/requirements.txt" as "one==1.0.0"
    And the branch takes it out
    And the nightly makes it "one==1.1.0" on main
    When the branch is brought in step
    Then it is "conflict", with "tests/requirements.txt" named
    And the branch is as it was

  Scenario: A file that can't be settled leaves one that could be as it was too
    Given both will move "one" in "tests/requirements.txt"
    And main and the branch had the file "src/one.py" as "x = 1"
    And the branch makes it "x = 2"
    And the nightly makes it "x = 3" on main
    When the branch is brought in step
    Then it is "conflict", with "src/one.py" named
    And the branch is as it was

  Scenario: A requirements lock has main's versions, but for what the branch changed
    Given main and the branch had the lock "tests/requirements.lock" of:
      | package | base  | branch | main  |
      | both    | 1.0.0 | 1.3.0  | 1.2.0 |
      | dropped | 1.0.0 |        | 1.1.0 |
      | fresh   |       | 2.0.0  |       |
      | gone    | 1.0.0 | 1.0.0  |       |
      | moved   | 1.0.0 | 1.0.0  | 1.1.0 |
      | newer   | 1.0.0 | 1.1.0  | 1.2.0 |
      | wanted  |       |        | 4.0.0 |
    When the branch is brought in step
    Then it is "stepped", with "tests/requirements.lock" settled
    And the lock holds "both 1.3.0, fresh 2.0.0, moved 1.1.0, newer 1.2.0, wanted 4.0.0", each with its own sum

  Scenario: Comments on what needs a package are main's where its version is the same
    Given main and the branch had the file "requirements.lock" as "one==1.0.0 ⏎     # via a"
    And the branch makes it "one==1.0.0 ⏎     # via b"
    And the nightly makes it "one==1.0.0 ⏎     # via c" on main
    When the branch is brought in step
    Then it is "stepped", with "requirements.lock" settled
    And "requirements.lock" is "one==1.0.0 ⏎     # via c"

  Scenario: A package main took out and the branch moved is left for its author
    Given main and the branch had the lock "tests/requirements.lock" of:
      | package | base  | branch | main  |
      | one     | 1.0.0 | 1.1.0  |       |
    When the branch is brought in step
    Then it is "conflict", with "tests/requirements.lock" named

  Scenario Outline: A package that <who> took back in <lock> is left for its author
    Given main and the branch had "one" in "<lock>" at "2.0.0", "<branch>" and "<main>"
    When the branch is brought in step
    Then it is "conflict", with "<lock>" named
    And the branch is as it was

    Examples:
      | lock                    | who        | branch | main  |
      | tests/requirements.lock | the branch | 1.9.0  | 2.1.0 |
      | tests/requirements.lock | main       | 2.1.0  | 1.9.0 |
      | Cargo.lock              | the branch | 1.9.0  | 2.1.0 |
      | Cargo.lock              | main       | 2.1.0  | 1.9.0 |
      | package-lock.json       | the branch | 1.9.0  | 2.1.0 |
      | package-lock.json       | main       | 2.1.0  | 1.9.0 |

  Scenario: A Cargo.lock keeps what the branch's own crate needs beside main's versions
    Given main and the branch had a Cargo.lock whose crate "own" needs:
      | crate | base  | branch | main  |
      | moved | 1.0.0 | 1.0.0  | 1.0.1 |
      | newer | 1.0.0 | 1.0.1  | 1.0.2 |
      | fresh |       | 2.0.0  |       |
      | extra |       |        | 3.0.0 |
    When the branch is brought in step
    Then it is "stepped", with "Cargo.lock" settled
    And the Cargo.lock holds "extra 3.0.0, fresh 2.0.0, moved 1.0.1, newer 1.0.2", all needed by "own"

  Scenario Outline: A Cargo.lock is left for its author where <case>
    Given main and the branch had the crates "<base>" in Cargo.lock
    And the branch makes them "<branch>", and the nightly "<main>"
    When the branch is brought in step
    Then it is "conflict", with "Cargo.lock" named

    Examples:
      | case                                       | base             | branch                   | main                     |
      | both changed a crate of several versions   | a 1.0.0, a 2.0.0 | a 1.0.0, a 2.1.0         | a 1.0.0, a 2.2.0         |
      | a crate needs one that is gone             | a 1.0.0, b 1.0.0, c 1.0.0 | a 1.1.0 needs b, b 1.0.0, c 1.1.0 | a 1.0.0, c 1.2.0 |
      | a need would have to name its version      | a 1.0.0, b 1.0.0, c 1.0.0 | a 1.1.0 needs b, b 1.0.0, c 1.1.0 | a 1.0.0, b 1.0.0, b 2.0.0, c 1.2.0 |
      | the same version has other contents        | a 1.0.0, b 1.0.0 | a 1.1.0 needs b, b 1.0.0 | a 1.1.0, b 1.0.0         |
      | it holds something else                    | a 1.0.0          | a 1.1.0, patch           | a 1.2.0                  |

  Scenario: A package-lock.json has main's versions, but for what the branch changed
    Given main and the branch had a package-lock.json of:
      | package | base  | branch | main  |
      | both    | 1.0.0 | 1.3.0  | 1.2.0 |
      | dropped | 1.0.0 |        | 1.1.0 |
      | fresh   |       | 2.0.0  |       |
      | moved   | 1.0.0 | 1.0.0  | 1.1.0 |
    When the branch is brought in step
    Then it is "stepped", with "package-lock.json" settled
    And the package-lock.json holds "both 1.3.0, fresh 2.0.0, moved 1.1.0", in that order, as its root asks

  # --- A repository's pull requests: in-step.sh --------------------------------------------

  Scenario: Every open pull request a person has is brought in step, drafts too
    Given the nightly moved "one" to "1.1.0" on main
    And the open pull requests:
      | number | branch | how                |
      | 1      | clean  |                    |
      | 2      | beside | adds a requirement |
      | 3      | other  | changes the code   |
    When the open pull requests are brought in step
    Then "clean, beside" are pushed, each with main merged in and "one" at "1.1.0"
    And "other" is not pushed
    And what is told is "stepped 1, stepped 2, conflict 3"
    And no conflicting file is named in the log or the summary
    And the clone is where it was

  Scenario Outline: One <case> is left alone
    Given the nightly moved "one" to "1.1.0" on main
    And the open pull requests:
      | number | branch   | how   |
      | 1      | <branch> | <how> |
    When the open pull requests are brought in step
    Then "<branch>" is not pushed
    And nothing is told

    Examples:
      | case                        | branch          | how                    |
      | a bot opened                | pubfleet-floors | is a bot's             |
      | of a release                | release/v1.2.0  |                        |
      | of the nightly's own        | pubrules-nightly |                       |
      | from a fork                 | feature         | is from a fork         |
      | in the merge queue          | feature         | is in the merge queue  |

  Scenario: One its author pushed to meanwhile waits for the next night
    Given the nightly moved "one" to "1.1.0" on main
    And the open pull requests:
      | number | branch | how                     |
      | 1      | busy   | is pushed to meanwhile  |
      | 2      | clean  |                         |
    When the open pull requests are brought in step
    Then "clean" are pushed, each with main merged in and "one" at "1.1.0"
    And what is told is "stepped 2"
    And the log warns that #1 was not pushed

  Scenario: One whose push GitHub refuses is told, and the others go on
    Given the nightly moved "one" to "1.1.0" on main
    And the open pull requests:
      | number | branch  | how                     |
      | 1      | refused | may not be pushed to    |
      | 2      | clean   |                         |
    When the open pull requests are brought in step, and one fails
    Then "clean" are pushed, each with main merged in and "one" at "1.1.0"
    And what is told is "failed 1, stepped 2"

  Scenario: One that fails is told, and the others go on
    Given the nightly moved "one" to "1.1.0" on main
    And the open pull requests:
      | number | branch | how               |
      | 1      | gone   | has no branch     |
      | 2      | clean  |                   |
    When the open pull requests are brought in step, and one fails
    Then "clean" are pushed, each with main merged in and "one" at "1.1.0"
    And what is told is "failed 1, stepped 2"

  Scenario: With none open, nothing is done
    When the open pull requests are brought in step
    Then nothing is told

  # --- The workflow and the message ---------------------------------------------------------

  Scenario: The nightly does it after its own merges, and before it watches a deploy
    When I parse the workflow "nightly.yml"
    Then in-step.sh runs after update.sh and before deploys.sh, whatever they did
    And not in a security pass alone, which would push each branch twice a night
    And its token is its own, for that repository alone

  Scenario: The night's message lists them, and doesn't count them
    Given the jobs told:
      | repo | state    | text                           | pr |
      | o/a  | merged   | updates are green, merged      | 1  |
      | o/a  | stepped  | in step with main              | 2  |
      | o/b  | stepped  | in step with main              | 3  |
      | o/b  | conflict | conflicts with main in 1 file  | 4  |
    When the message is written
    Then it reads:
      """
      *Nightly*: 1 merged, 0 for you, 0 failed, 1 with nothing new. <https://run|The run>
      *Merged*: a <https://github.com/o/a/pull/1|#1>
      *Open pull requests, now in step with main*: a <https://github.com/o/a/pull/2|#2>, b <https://github.com/o/b/pull/3|#3>
      *Open pull requests that conflict with main in more than versions*: b <https://github.com/o/b/pull/4|#4>
      """
