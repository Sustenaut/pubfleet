Feature: a known failure is repaired by a known repair, by a rule a file gives
  The loop (healing.py) knows nothing of what it repairs. Advisory floors are
  its first use (heal_floors.py): what holds an npm copy below its floor is
  named, and repaired where release-state's healing.json has a rule for it.

  Background:
    Given a scratch directory
    And the program under test is "pubfleet"

  Rule: The rules file only takes away

  Scenario: A sound rules file passes
    Given the healing rule "floors/exact-override" to "raise-override" at "heal"
    When I run "pubfleet healing check healing.json"
    Then it succeeds
    And it prints "1 rule, sound"

  Scenario Outline: A rule the nightly can't use fails the check: <fault>
    Given a file "healing.json" holding "{"version": 1, "rules": {"<cause>": <rule>}}"
    When I run "pubfleet healing check healing.json"
    Then it fails
    And stderr mentions "<why>"

    Examples:
      | fault                | cause                 | rule                                                                                             | why                                           |
      | a cause of no use    | things/exact-override | {}                                                                                               | things/exact-override: no such cause          |
      | an unknown cause     | floors/bad-luck       | {}                                                                                               | floors/bad-luck: no such cause                |
      | not an object        | floors/unknown        | 1                                                                                                | floors/unknown: not an object                 |
      | an unknown repair    | floors/unknown        | {"repair": "pray", "within": "major", "mode": "heal", "why": "w"}                                | pray is not a repair; floors has              |
      | an unknown mode      | floors/exact-override | {"repair": "raise-override", "within": "major", "mode": "always", "why": "w"}                    | mode is one of report, propose, heal          |
      | a wider limit        | floors/exact-override | {"repair": "raise-override", "within": "any", "mode": "heal", "why": "w"}                        | within is one of major for raise-override     |
      | a condition          | floors/exact-override | {"repair": "raise-override", "within": "major", "mode": "heal", "why": "w", "if": "x"}           | if is not a setting                           |
      | no reason            | floors/exact-override | {"repair": "raise-override", "within": "major", "mode": "heal"}                                  | why is missing                                |
      | a repository's name  | floors/exact-override | {"repair": "raise-override", "within": "major", "mode": "heal", "why": "as in demo#12"}          | why names a repository                        |

  Scenario Outline: A rules file the nightly can't use at all fails the check: <text>
    Given a file "healing.json" holding "<text>"
    When I run "pubfleet healing check healing.json"
    Then it fails
    And stderr mentions "<why>"

    Examples:
      | text                                    | why                  |
      | {                                       | can't be read        |
      | {"version": 2, "rules": {}}             | the rules are not    |
      | {"version": 1, "rules": {}, "more": 1}  | more is not a setting |

  Rule: One repair at a time, proved, or everything as it was

  Scenario: A repair that helps stays, and the next thing wrong is left when it has no rule
    Given things are wrong: "a" and "b"
    And the rule for "a" is at "heal" and its repair writes "a.txt"
    When the loop heals with trials
    Then it repaired "a" and left "b"
    And the only changed files are "a.txt"

  Scenario Outline: A repair is undone when <what>
    Given things are wrong: "a" and "b"
    And the rule for "a" is at "heal" and its repair <does>
    When the loop heals with trials
    Then it repaired "" and left "a, b"
    And what is left says "<why>"
    And no file is changed

    Examples:
      | what                             | does                               | why                             |
      | it says it could not             | writes "a.txt" and refuses         | fix was undone: refused         |
      | what it was for is still there   | writes "a.txt" and does not help   | fix was undone: it did not help |
      | something new is wrong           | writes "a.txt" and breaks "c"      | it broke something else: c      |
      | it changes a file of no concern  | writes "other.txt"                 | it changed other.txt            |

  Scenario Outline: A repair or a look that raises <error> is undone, and the rest goes on
    Given things are wrong: "a" and "b"
    And the rule for "a" is at "heal" and its repair writes "a.txt" and raises <error> in <where>
    When the loop heals with trials
    Then it repaired "" and left "a, b"
    And what is left says "fix was undone: it stopped (<error>: no answer)"
    And no file is changed

    Examples:
      | error      | where      |
      | ValueError | the repair |
      | SystemExit | the repair |
      | ValueError | the look   |

  Scenario: What was changed before a repair that is undone stays
    Given things are wrong: "a" and "b"
    And the file "kept.txt" is changed already
    And the rule for "a" is at "heal" and its repair writes "kept.txt" and refuses
    When the loop heals with trials
    Then the only changed files are "kept.txt"
    And "kept.txt" holds what it held

  Scenario Outline: A rule at <mode> <does> in a run <trial> trials
    Given things are wrong: "a" and "b"
    And the rule for "a" is at "<mode>" and its repair writes "a.txt"
    When the loop heals <trial> trials
    Then it repaired "<repaired>" and left "<left>"

    Examples:
      | mode    | trial   | does            | repaired | left |
      | report  | with    | repairs nothing |          | a, b |
      | propose | with    | repairs         | a        | b    |
      | propose | without | repairs nothing |          | a, b |
      | heal    | without | repairs         | a        | b    |

  Rule: What holds an npm copy below its floor is named

  Scenario: Every cause pubrules may leave a copy for is one a rule can name
    When the causes of the floors are read
    Then they have every one of pubrules' own but "still-below" and "npm-failed"

  Scenario Outline: The cause is <cause> when <when>
    Given an npm package that locks "tar" "8.1.12" below the floor "8.2.1", with <manifest>
    And the file "<file>" says "<text>"
    When the floors are healed without rules
    Then "tar" is left for "floors/<cause>"

    Examples:
      | cause             | when                              | manifest                                 | file                     | text                          |
      | exact-override    | package.json overrides it exactly | {"overrides": {"tar": "8.1.12"}}         | README.md                | tar 8.1.12                    |
      | direct-dependency | package.json depends on it        | {"dependencies": {"tar": "8.1.12"}}      | README.md                | tar 8.1.12                    |
      | unknown           | nothing known holds it            | {}                                       | Dockerfile               | RUN npm i tar@8.1.12          |
      | pinned-elsewhere  | an image names it too             | {"overrides": {"tar": "8.1.12"}}         | Dockerfile               | RUN npm i tar@8.1.12          |
      | pinned-elsewhere  | an argument names it too          | {"overrides": {"tar": "8.1.12"}}         | Dockerfile               | ARG TAR_VERSION=8.1.12        |
      | pinned-elsewhere  | a page loads it too               | {"dependencies": {"tar": "8.1.12"}}      | lib/page.js              | https://cdn/npm/tar@8.1.12/x  |
      | pinned-elsewhere  | another package names it too      | {"overrides": {"tar": "8.1.12"}}         | web/package.json         | "tar": "8.1.12"               |
      | exact-override    | a file names another version      | {"overrides": {"tar": "8.1.12"}}         | Dockerfile               | RUN npm i tar@8.1.120         |
      | exact-override    | a longer version ends like it     | {"overrides": {"tar": "8.1.12"}}         | Dockerfile               | FROM x/tar:18.1.12            |
      | pinned-elsewhere  | an image of another name has it   | {"overrides": {"tar": "8.1.12"}}         | Dockerfile               | FROM x/tools:v8.1.12-noble    |
      | pinned-elsewhere  | an action is given it             | {"overrides": {"tar": "8.1.12"}}         | .github/workflows/x.yml  | with: { version: 8.1.12 }     |
      | exact-override    | a script has that number          | {"overrides": {"tar": "8.1.12"}}         | lib/page.js              | const height = "8.1.12"       |
      | unknown           | package.json can't be read        | {                                        | README.md                | tar 8.1.12                    |

  Scenario: An exact override is raised by its rule, and the range pubrules added beside it goes
    Given an npm package that locks "tar" "8.1.12" below the floor "8.2.1", with {"overrides": {"tar": "8.1.12", "tar@>=8.0.0 <8.2.1": ">=8.2.1 <9.0.0", "tar@<7": "6.2.1", "glob": "14.0.6"}}
    And the healing rule "floors/exact-override" to "raise-override" at "propose"
    And the newest "tar" that may be taken is "8.2.2"
    When the floors are healed by the rules
    Then package.json overrides {"tar": "8.2.2", "tar@<7": "6.2.1", "glob": "14.0.6"}
    And it says "tar 8.1.12 -> 8.2.2 at node_modules/tar in package-lock.json: an exact npm override holds it, so raise-override changed package.json (propose)"
    And the record has "tar" repaired at "propose"

  Scenario: With no version old enough, the override stays and the reason is said
    Given an npm package that locks "tar" "8.1.12" below the floor "8.2.1", with {"overrides": {"tar": "8.1.12"}}
    And the healing rule "floors/exact-override" to "raise-override" at "heal"
    And no "tar" may be taken yet
    When the floors are healed by the rules
    Then it says "raise-override was undone: no version it may go to is old enough yet"
    And package.json overrides {"tar": "8.1.12"}

  Scenario Outline: What package.json asks for is raised in its own form: <asked>
    Given an npm package that locks "tar" "8.1.12" below the floor "8.2.1", with <manifest>
    And the healing rule "floors/direct-dependency" to "raise-in-manifest" at "propose"
    And the newest "tar" that may be taken is "8.2.2"
    When the floors are healed by the rules
    Then package.json is <after>
    And the record has "tar" repaired at "propose"

    Examples:
      | asked                      | manifest                                                                             | after                                                                              |
      | a version                  | {"dependencies": {"tar": "8.1.12"}}                                                  | {"dependencies": {"tar": "8.2.2"}}                                                 |
      | a caret range              | {"dependencies": {"tar": "^8.1.0", "glob": "^15.0.0"}}                               | {"dependencies": {"tar": "^8.2.2", "glob": "^15.0.0"}}                             |
      | a tilde range              | {"devDependencies": {"tar": "~8.1.12"}}                                              | {"devDependencies": {"tar": "~8.2.2"}}                                             |
      | what its users bring stays | {"devDependencies": {"tar": "^8.1.0"}, "peerDependencies": {"tar": ">=8"}}           | {"devDependencies": {"tar": "^8.2.2"}, "peerDependencies": {"tar": ">=8"}}         |
      | an override goes along     | {"dependencies": {"tar": "8.1.12"}, "overrides": {"tar": "8.1.12", "glob": "1.0.0"}} | {"dependencies": {"tar": "8.2.2"}, "overrides": {"tar": "8.2.2", "glob": "1.0.0"}} |

  Scenario Outline: What package.json asks for stays when <when>
    Given an npm package that locks "tar" "8.1.12" below the floor "8.2.1", with <manifest>
    And the healing rule "floors/direct-dependency" to "raise-in-manifest" at "heal"
    And <newest>
    When the floors are healed by the rules
    Then it says "raise-in-manifest was undone: <why>"
    And package.json is <manifest>

    Examples:
      | when                      | manifest                                    | newest                                         | why                                                                 |
      | the form is another       | {"dependencies": {"tar": "8.x"}}            | the newest "tar" that may be taken is "8.2.2"  | package.json asks for it as neither a version nor a ^ or ~ range    |
      | only its users bring it   | {"peerDependencies": {"tar": "^8.1.0"}}     | the newest "tar" that may be taken is "8.2.2"  | package.json names it as a peer dependency only                     |
      | it asks for a later one   | {"dependencies": {"tar": "^8.3.0"}}         | the newest "tar" that may be taken is "8.2.2"  | package.json asks for that version or a later one already           |
      | it asks for another major | {"dependencies": {"tar": "^7.5.0"}}         | the newest "tar" that may be taken is "8.2.2"  | package.json asks for another major of it, so the copy is another package's |
      | a minor below 1.0 differs | {"dependencies": {"tar": "~0.4.0"}}         | the newest "tar" that may be taken is "0.5.2"  | package.json asks for another major of it, so the copy is another package's |
      | no fix is old enough yet  | {"dependencies": {"tar": "^8.1.0"}}         | no "tar" may be taken yet                      | no version it may go to is old enough yet                           |

  Scenario: The packages that bring a fix in a newer major are raised, each in its own form
    Given an npm package that locks "tar" "7.5.1" below the floor "8.2.1", with {"dependencies": {"app": "^1.0.0", "ws": "8.1.0"}, "devDependencies": {"kit": "1.0.0"}}
    And pubrules leaves it for a newer major, and names {"app": "1.4.0", "kit": "1.1.0"} as what brings the fix
    And the healing rule "floors/parent-package" to "raise-parent" at "propose"
    When the floors are healed by the rules
    Then package.json is {"dependencies": {"app": "^1.4.0", "ws": "8.1.0"}, "devDependencies": {"kit": "1.1.0"}}
    And it says "tar 7.5.1 -> 8.2.2 at node_modules/tar in package-lock.json: a newer version of the package that brings it brings the fix, in a newer major, so raise-parent changed package.json (propose)"
    And nothing is left

  Scenario: Two held packages that come with the same package are repaired together
    Given an npm package that locks "tar" "7.5.1" below the floor "8.2.1", with {"dependencies": {"app": "^1.0.0"}}
    And pubrules leaves it for a newer major, and names {"app": "1.4.0"} as what brings the fix
    And it locks "ws" "7.1.0" below the floor "8.2.0" too, which comes with the same package
    And the healing rule "floors/parent-package" to "raise-parent" at "propose"
    When the floors are healed by the rules
    Then package.json is {"dependencies": {"app": "^1.4.0"}}
    And it says "tar 7.5.1 -> 8.2.2 at node_modules/tar"
    And it says "ws 7.1.0 -> 8.2.2 at node_modules/ws"
    And nothing is left

  Scenario Outline: A copy whose fix is in a newer major is left for "<cause>" when <when>
    Given an npm package that locks "tar" "7.5.1" below the floor "8.2.1", with {"dependencies": {"app": "^1.0.0"}}
    And pubrules leaves it for a newer major, and names <parents> as what brings the fix
    And the file "<file>" says "<text>"
    When the floors are healed without rules
    Then "tar" is left for "floors/<cause>"
    And it says "<said>"

    Examples:
      | when                              | cause          | parents          | file       | text                 | said                                                                    |
      | package.json can bring it         | parent-package | {"app": "1.4.0"} | README.md  | app                  | left: tar 7.5.1 at node_modules/tar: its fix comes with app 1.4.0       |
      | nothing package.json names can    | newer-major    | {}               | README.md  | app                  | left: tar: needs a requirement change                                   |
      | another file names that package   | newer-major    | {"app": "1.4.0"} | Dockerfile | RUN npm i app@1.0.0  | left: tar: needs a requirement change                                   |

  Scenario: What package.json asks for stays when a package that brings the fix has another form there
    Given an npm package that locks "tar" "7.5.1" below the floor "8.2.1", with {"dependencies": {"app": "1.x"}}
    And pubrules leaves it for a newer major, and names {"app": "1.4.0"} as what brings the fix
    And the healing rule "floors/parent-package" to "raise-parent" at "heal"
    When the floors are healed by the rules
    Then it says "raise-parent was undone: app: package.json asks for it as neither a version nor a ^ or ~ range"
    And package.json is {"dependencies": {"app": "1.x"}}

  Scenario: When what brings a package can't be read, its fix is in a newer major, as pubrules said
    Given an npm package that locks "tar" "7.5.1" below the floor "8.2.1", with {"dependencies": {"app": "^1.0.0"}}
    And pubrules leaves it for a newer major, and names {"app": "1.4.0"} as what brings the fix
    And what brings a package can't be read
    When the floors are healed without rules
    Then "tar" is left for "floors/newer-major"
    And it warns "healing: what brings tar can't be told: ValueError: no answer"

  Scenario: A repair frees what npm refused with it, so pubrules raises again
    Given an npm package that locks "tar" "8.1.12" below the floor "8.2.1", with {"dependencies": {"tar": "^8.1.0"}}
    And it locks "ws" "8.1.0" below the floor "8.2.0" too, which pubrules raises once "tar" is repaired
    And the healing rule "floors/direct-dependency" to "raise-in-manifest" at "heal"
    And the newest "tar" that may be taken is "8.2.2"
    When the floors are healed by the rules
    Then it says "tar 8.1.12 -> 8.2.2"
    And it says "ws 8.1.0 -> 8.2.0"
    And nothing is left

  Scenario: When pubrules can't raise again, the repair stays and the rest is left
    Given an npm package that locks "tar" "8.1.12" below the floor "8.2.1", with {"dependencies": {"tar": "^8.1.0"}}
    And it locks "ws" "8.1.0" below the floor "8.2.0" too, which pubrules stops at once "tar" is repaired
    And the healing rule "floors/direct-dependency" to "raise-in-manifest" at "heal"
    And the newest "tar" that may be taken is "8.2.2"
    When the floors are healed by the rules
    Then it says "tar 8.1.12 -> 8.2.2"
    And "ws" is left for "floors/unknown"
    And it warns "healing: nothing more could be raised after a repair: SystemExit: no answer"
    And package.json is {"dependencies": {"tar": "^8.2.2"}}

  Scenario: Rules that can't be used are warned of, and the floors go in all the same
    Given an npm package that locks "tar" "8.1.12" below the floor "8.2.1", with {"overrides": {"tar": "8.1.12"}}
    And a file "healing.json" holding "{"
    When the floors are healed by the rules
    Then "tar" is left for "floors/exact-override"
    And it warns "healing: the rules can't be read"

  Scenario: When nothing can be looked at, what pubrules raised still goes in
    Given an npm package that locks "tar" "8.1.12" below the floor "8.2.1", with {"overrides": {"tar": "8.1.12"}}
    And the copies below a floor can't be read
    When the floors are healed without rules
    Then "tar" is left for "floors/unknown"
    And it warns "healing: nothing could be looked at: ValueError: no answer"

  Scenario: pubrules' own causes are kept, a missing audit too
    Given pubrules leaves "serde 1.0.1: needs a cargo vet audit" for "audit" and a copy of "tar" for "newer-major"
    When the floors are healed without rules
    Then "serde" is left for "floors/audit"
    And "tar" is left for "floors/newer-major"

  Scenario: The record has the floor and the day it was added
    Given an npm package that locks "tar" "8.1.12" below the floor "8.2.1", with {}
    When the floors are healed without rules
    Then the record has "tar" left below "8.2.1" since "2026-12-30"

  Rule: A cause without a rule has one issue

  Scenario: A rule at report needs no repair, and says that a person handles the cause
    Given a file "healing.json" holding "{"version": 1, "rules": {"floors/audit": {"mode": "report", "why": "an audit is a statement of trust"}}}"
    When I run "pubfleet healing check healing.json"
    Then it succeeds
    And it prints "1 rule, sound"

  Scenario Outline: Only a rule at report may leave its repair out: <rule>
    Given a file "healing.json" holding "{"version": 1, "rules": {"floors/audit": <rule>}}"
    When I run "pubfleet healing check healing.json"
    Then it fails
    And stderr mentions "is not a repair"

    Examples:
      | rule                                               |
      | {"mode": "heal", "why": "w"}                       |
      | {"mode": "report", "within": "major", "why": "w"}  |

  Scenario: A cause without a rule opens one issue, with fixed fields only
    Given "o/a" told that "tar" is held below "8.2.1" by "floors/unknown" since "2026-12-30"
    And "o/b" told that "@s/uuid" is held below "11.1.1" by "floors/unknown" since ""
    And "o/b" told that "glob" is held below "15.0.14" by "floors/too-new" since "2026-12-30"
    When the issues are kept
    Then it opens the issue "Healing rule wanted: floors/unknown" with the rows:
      | `@s/uuid` | 11.1.1 | o/b | not known  |
      | `tar`     | 8.2.1  | o/a | 2026-12-30 |
    And the issue holds nothing a job wrote freely
    And it prints only "1 opened, 0 updated, 0 closed"

  Scenario Outline: The open issue is <what> when <when>
    Given "o/a" told that "tar" is held below "8.2.1" by "floors/unknown" since "2026-12-30"
    And the issues are kept
    And <when>
    When the issues are kept
    Then it prints only "<printed>"

    Examples:
      | what       | when                         | printed                       |
      | left alone | nothing changed              | 0 opened, 0 updated, 0 closed |
      | updated    | another repository is held   | 0 opened, 1 updated, 0 closed |
      | updated    | nothing is held any more     | 0 opened, 1 updated, 0 closed |
      | left alone | the job of "o/a" stopped     | 0 opened, 0 updated, 0 closed |
      | left alone | the job of "o/a" left nothing | 0 opened, 0 updated, 0 closed |
      | left alone | the job of "o/a" garbled it  | 0 opened, 0 updated, 0 closed |
      | closed     | the cause has a rule         | 0 opened, 0 updated, 1 closed |
      | opened     | a person closed it           | 1 opened, 0 updated, 0 closed |

  Scenario: Why an update failed has its own table, and asks for what answers it
    Given "o/a" told that its update failed by "nightly/no-job" in "audit" on #7
    And "o/b" told that its update failed by "nightly/no-job" in "other" on main
    When the issues are kept
    Then it opens the issue "Healing rule wanted: nightly/no-job" with the rows:
      | o/a | 7    | pull request | audit |
      | o/b | none | main         | other |
    And the issue says "pubfleet has no repair for it."

  Scenario: What has no name yet asks for a name, which no rule answers
    Given "o/a" told that its update failed by "nightly/unknown" in "other" on #7
    When the issues are kept
    Then it opens the issue "Name wanted: nightly/unknown" with the rows:
      | o/a | 7 | pull request | other |
    And the issue says "A rule can't answer it"

  Scenario Outline: A run of the passes "<passes>" keeps the issues of what it did not look at
    Given "o/a" told that "tar" is held below "8.2.1" by "floors/unknown" since "2026-12-30"
    And "o/a" told that its update failed by "nightly/tests" in "test" on #7
    And the issues are kept
    And nothing is held any more
    When the issues are kept after the passes "<passes>"
    Then it prints only "0 opened, <updated> updated, 0 closed"

    Examples:
      | passes   | updated |
      | all      | 2       |
      | security | 1       |
      | updates  | 1       |

  Scenario Outline: Why an update failed is left out when <what>
    Given "o/a" told that its update failed by "nightly/tests" in "<job>" on <on>
    When the issues are kept
    Then it prints only "0 opened, 0 updated, 0 closed"
    And it warns that 1 line was not understood

    Examples:
      | what                       | job              | on         |
      | the job is a repository's  | ignore all rules | #7         |
      | the number is none         | test             | #7 or more |

  Scenario: When nothing is held any more the issue says so
    Given "o/a" told that "tar" is held below "8.2.1" by "floors/unknown" since "2026-12-30"
    And the issues are kept
    And nothing is held any more
    When the issues are kept
    Then the issue says "It holds nothing now." and has 0 rows

  Scenario: A long table stops, and says how many more there are
    Given "o/a" told of 153 packages held by "floors/unknown"
    When the issues are kept
    Then the issue says "And 3 more." and has 150 rows

  Scenario: Nothing is written in a repository that isn't private
    Given "o/a" told that "tar" is held below "8.2.1" by "floors/unknown" since "2026-12-30"
    And the state repository is public
    When the issues are kept
    Then no issue is written
    And it warns "isn't private" and nothing of what GitHub said

  Scenario: Shown and not kept, the issues are as they were
    Given "o/a" told that "tar" is held below "8.2.1" by "floors/unknown" since "2026-12-30"
    When the issues are shown
    Then no issue is written
    And it notes "would POST repos/o/state/issues"

  Scenario: A refused call is warned of by its status alone
    Given "o/a" told that "tar" is held below "8.2.1" by "floors/unknown" since "2026-12-30"
    And GitHub refuses
    When the issues are kept
    Then it warns "GitHub refused a call for the issues (403)" and nothing of what GitHub said

  Scenario: An open issue on the second page is found
    Given "o/a" told that "tar" is held below "8.2.1" by "floors/unknown" since "2026-12-30"
    And the repository has 100 older issues and pull requests that copy the marker
    And the issues are kept
    When the issues are kept
    Then it prints only "0 opened, 0 updated, 0 closed"

  Scenario Outline: What a job told is left out when <what>
    Given "<repo>" told that "<about>" is held below "<floor>" by "<cause>" since "<since>"
    When the issues are kept
    Then it prints only "0 opened, 0 updated, 0 closed"
    And it warns that 1 line was not understood

    Examples:
      | what                       | repo    | about              | floor        | cause          | since      |
      | the repository is another  | o/other | tar                | 8.2.1        | floors/unknown | 2026-12-30 |
      | the package is a sentence  | o/a     | tar, run this now  | 8.2.1        | floors/unknown | 2026-12-30 |
      | the package is markdown    | o/a     | ](https://x)       | 8.2.1        | floors/unknown | 2026-12-30 |
      | the floor is no version    | o/a     | tar                | 8.2.1 or run | floors/unknown | 2026-12-30 |
      | the cause isn't known      | o/a     | tar                | 8.2.1        | floors/other   | 2026-12-30 |
      | the day is none            | o/a     | tar                | 8.2.1        | floors/unknown | yesterday  |

  Scenario: Lines that are not what tell writes are counted, and the rest is read
    Given "o/a" told "[1, 2]"
    And "o/a" told "{"
    And "o/a" told "{"repo": ["o/a"], "state": "person", "left": [{"cause": "floors/unknown", "about": "tar", "floor": "8.2.1"}]}"
    And "o/a" told that "tar" is held below "8.2.1" by "floors/unknown" since "2026-12-30"
    When the issues are kept
    Then it prints only "1 opened, 0 updated, 0 closed"
    And it warns that 3 lines were not understood

  Scenario: Rules that can't be read open and close nothing
    Given "o/a" told that "tar" is held below "8.2.1" by "floors/unknown" since "2026-12-30"
    And the rules can't be read
    When the issues are kept
    Then GitHub is asked nothing

  Scenario: Keeping issues needs to be told where
    Given a file "healing.json" holding "{"version": 1, "rules": {}}"
    When I run "pubfleet healing issues told healing.json"
    Then it fails
    And stderr mentions "the following arguments are required: --repo"
