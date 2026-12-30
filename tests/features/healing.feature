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
    When I run "pubfleet healing --check healing.json"
    Then it succeeds
    And it prints "1 rule, sound"

  Scenario Outline: A rule the nightly can't use fails the check: <fault>
    Given a file "healing.json" holding "{"version": 1, "rules": {"<cause>": <rule>}}"
    When I run "pubfleet healing --check healing.json"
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
    When I run "pubfleet healing --check healing.json"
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
