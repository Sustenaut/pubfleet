Feature: pubfleet waves --next finds the next wave of the night's releases
  pubrules' release-wave workflow keeps each repository's `pubrel ready --json` report in a
  directory. A repository is due when its report is ready and plans its package. The next
  wave is every due repository none of whose dependencies, however far down, is due: those
  release first, and the ones that need them follow in a later wave, once the nightly's bump
  moved their pins. It writes the body the engine's POST /waves takes.

  Background:
    Given a scratch directory
    And the program under test is "pubfleet"
    And the repository "example-org/base" is the package "base"
    And the repository "example-org/middle" is the package "middle", which needs "base"
    And the repository "example-org/top" is the package "top", which needs "middle"
    And the repository "example-org/apart" is the package "apart"

  Scenario: Only due repositories whose dependencies are none of them due go first
    Given "example-org/base" is due to release 0.2.0
    And "example-org/top" is due to release 1.1.0
    And "example-org/apart" is due to release 0.9.0
    When I find the next wave
    Then it succeeds
    And the wave is base 0.2.0 and apart 0.9.0, each at its commit with its plan SHA-256
    And stderr mentions "waiting: example-org/top: waits for example-org/base"
    And it prints "the next wave: 2 packages (apart, base)"

  Scenario: A repository waits for a due dependency however far down
    Given "example-org/base" is due to release 0.2.0
    And "example-org/middle" is not ready: "audit/middle-0.3.0.md is missing"
    And "example-org/top" is due to release 1.1.0
    When I find the next wave
    Then the wave is base 0.2.0
    And stderr mentions "not due: example-org/middle: not ready: audit/middle-0.3.0.md is missing"
    And stderr mentions "waiting: example-org/top: waits for example-org/base"

  Scenario: A dependency with nothing to release holds nothing back
    Given "example-org/middle" has nothing to release
    And "example-org/top" is due to release 1.1.0
    When I find the next wave
    Then the wave is top 1.1.0
    And stderr mentions "not due: example-org/middle: nothing to release"

  Scenario: Two due repositories that need each other wait
    Given the repository "example-org/base" is the package "base", which needs "apart"
    And the repository "example-org/apart" is the package "apart", which needs "base"
    And "example-org/base" is due to release 0.2.0
    And "example-org/apart" is due to release 0.9.0
    When I find the next wave
    Then it succeeds
    And the wave is empty
    And stderr mentions "waiting: example-org/apart: in a cycle with another due repository"

  Scenario: A wave holds at most 32 packages
    Given 33 more repositories, each due and needing nothing
    When I find the next wave
    Then the wave holds 32 packages
    And stderr mentions "over the wave's 32 packages"

  Scenario: A wave of one package leaves the others for the next
    Given "example-org/base" is due to release 0.2.0
    And "example-org/apart" is due to release 0.9.0
    When I find the next wave of "apart" only
    Then it succeeds
    And the wave is apart 0.9.0
    And stderr mentions "waiting: example-org/base: this wave is of apart only"

  Scenario: One package is released however many others are due
    Given 33 more repositories, each due and needing nothing
    When I find the next wave of "extra32" only
    Then it succeeds
    And the wave is extra32 1.0.0

  Scenario: One package goes with the versions it has, whatever it needs is due
    Given "example-org/base" is due to release 0.2.0
    And "example-org/middle" is due to release 0.3.0
    And "example-org/top" is due to release 0.4.0
    When I find the next wave of "top" only
    Then it succeeds
    And the wave is top 0.4.0
    And stderr mentions "waiting: example-org/middle: this wave is of top only"

  Scenario Outline: One package that is not due is refused, and says why
    Given "example-org/base" is due to release 0.2.0
    And "example-org/middle" is due to release 0.3.0
    And "example-org/apart" is not ready: "audit/apart-0.9.0.md is missing"
    When I find the next wave of "<package>" only
    Then it fails
    And the wave is empty
    And stderr mentions "pubfleet waves: no wave: <why>"

    Examples:
      | package | why                                                          |
      | apart   | apart is not due: not ready: audit/apart-0.9.0.md is missing |
      | nothing | nothing is not due: no repository here reports it            |

  Scenario Outline: A report that plans nothing to release is not due
    Given "example-org/base" reports <report>
    When I find the next wave
    Then it succeeds
    And the wave is empty
    And stderr mentions "not due: example-org/base: <why>"

    Examples:
      | report                      | why                                            |
      | no report                   | `pubrel ready` printed no report               |
      | no package                  | no package (release.json names none)           |
      | no commit                   | no commit                                      |
      | ready, with no plan SHA-256 | `pubrel ready` gave no plan SHA-256 or version |
      | not ready, with no reason   | not ready                                      |
      | ready, of another commit    | the report is of another commit                |

  Scenario: A file that is no report fails, and the rest still plan
    Given "example-org/base" is due to release 0.2.0
    And a report file that is not JSON
    When I find the next wave
    Then it fails
    And stderr mentions "is no report of `pubrel ready`"
    And stderr mentions "no wave, since the above could not be read"
    And the wave is empty

  Scenario: A report of a repository the repos file doesn't list fails, and is left out
    Given "example-org/base" is due to release 0.2.0
    And "example-org/elsewhere" is due to release 3.0.0
    When I find the next wave
    Then it fails
    And stderr mentions "example-org/elsewhere is not in the repos file"
    And the wave is empty

  Scenario: A repository that can't be read fails the wave
    Given "example-org/base" is due to release 0.2.0
    And the repository "example-org/apart" can't be read
    When I find the next wave
    Then it fails
    And stderr mentions "example-org/apart"
    And the wave is empty

  Scenario: Without --out the wave is printed
    Given "example-org/base" is due to release 0.2.0
    When I find the next wave, printed
    Then it succeeds
    And the printed wave is base 0.2.0

  Rule: The next tier of a wave that was approved as a list

    Background:
      Given "example-org/base" is due to release 0.2.0
      And "example-org/middle" is due to release 0.3.0
      And "example-org/top" is due to release 1.1.0
      And "example-org/apart" is due to release 0.9.0

    Scenario Outline: Each package is tried once, and one that isn't released holds back what needs it
      Given the approved wave is <wave>
      When I find the next tier
      Then it succeeds
      And the tier is "<tier>"
      And out of the wave is "<out>"
      And held back is "<held>"

      Examples:
        | wave                                                       | tier        | out | held                                                                                              |
        | base waiting, middle waiting, top waiting, apart waiting   | apart, base |     | middle: needs example-org/base; top: needs example-org/base, example-org/middle                   |
        | base released, middle waiting, top waiting, apart released | middle      |     | top: needs example-org/middle                                                                     |
        | base released, middle released, top waiting                | top         |     |                                                                                                   |
        | base failed, middle waiting, top waiting, apart waiting    | apart       |     | middle: needs example-org/base (failed); top: needs example-org/base (failed), example-org/middle |
        | base moved, middle waiting                                 |             |     | middle: needs example-org/base (moved)                                                            |
        | base left-out, middle waiting                              |             |     | middle: needs example-org/base (left-out)                                                         |
        | base nothing, middle waiting                               | middle      |     |                                                                                                   |
        | base released, middle released, top released               |             |     |                                                                                                   |

    Scenario: One that became due after the start holds nobody back, and isn't released
      Given the approved wave is middle waiting, apart released
      When I find the next tier
      Then the tier is "middle"
      And held back is ""

    Scenario: One whose main moved since the start is out, and holds back what needs it
      Given the approved wave is base waiting, middle waiting, apart waiting
      And "example-org/base" was approved at another commit
      When I find the next tier
      Then it succeeds
      And the tier is "apart"
      And out of the wave is "base moved: main moved from 000000000000, which was approved, to 4d4166b37da2"
      And held back is "middle: needs example-org/base (moved)"
      And stderr mentions "out of this wave: example-org/base: main moved"

    Scenario: One that turns out not to be ready is out, and holds back what needs it
      Given the approved wave is base waiting, middle waiting
      And "example-org/base" is not ready: "audit/base-0.2.0.md is missing"
      When I find the next tier
      Then the tier is ""
      And out of the wave is "base left-out: not ready: audit/base-0.2.0.md is missing"
      And held back is "middle: needs example-org/base (left-out)"

    Scenario: One that turns out to have nothing to release is out, and holds back nobody
      Given the approved wave is base waiting, middle waiting
      And "example-org/base" has nothing to release
      When I find the next tier
      Then the tier is "middle"
      And out of the wave is "base nothing: nothing to release"

    Scenario: One that no report came for waits for the next tier, and holds back what needs it
      Given the approved wave is base waiting, middle waiting
      And no report came for "example-org/base"
      When I find the next tier
      Then the tier is ""
      And out of the wave is ""
      And held back is "base: no report of it came; middle: needs example-org/base"

    Scenario: One whose report names no commit is out, and not as moved
      Given the approved wave is base waiting
      And "example-org/base" reports no commit
      When I find the next tier
      Then the tier is ""
      And out of the wave is "base left-out: no commit"

    Scenario: One that releases another package than was approved is out
      Given the approved wave is base waiting
      And "example-org/base" was approved as the package "basis"
      When I find the next tier
      Then the tier is ""
      And out of the wave is "basis left-out: it releases base, and basis was approved"

    Scenario: Two that need each other are held back
      Given the repository "example-org/base" is the package "base", which needs "apart"
      And the repository "example-org/apart" is the package "apart", which needs "base"
      And the approved wave is base waiting, apart waiting
      When I find the next tier
      Then the tier is ""
      And held back is "apart: in a cycle with another package of the wave; base: in a cycle with another package of the wave"

    Scenario: A tier holds at most 32 packages, and the rest go in the next
      Given 33 more repositories, each due and needing nothing
      And the approved wave is those 33
      When I find the next tier
      Then the wave holds 32 packages
      And held back is "extra32: over the tier's 32 packages"

    Scenario Outline: A list that can't be used gives no tier
      Given the approved wave's file holds <text>
      When I find the next tier
      Then it fails
      And stderr mentions "<why>"
      And the wave is empty

      Examples:
        | text                                                                                                       | why                             |
        | not json                                                                                                   | approved.json can't be read     |
        | {"packages": []}                                                                                           | approved.json lists no packages |
        | {"packages": [{"repository": "example-org/base", "package": "base", "sha": "main", "outcome": "waiting"}]} | a package needs repository      |

    Scenario: A list that names a repository twice gives no tier
      Given the approved wave is base waiting, base released
      When I find the next tier
      Then it fails
      And stderr mentions "approved.json lists example-org/base twice"
      And the wave is empty

    Scenario: A list that names a repository the repos file doesn't gives no tier
      Given the approved wave is base waiting, elsewhere waiting
      When I find the next tier
      Then it fails
      And stderr mentions "example-org/elsewhere is not in the repos file"
      And the wave is empty

  Rule: What a wave of one package has to look at

    Scenario Outline: The repository of the package, and none of those it needs
      When I ask what a wave of "<package>" looks at
      Then it succeeds
      And it looks at "<repositories>"

      Examples:
        | package | repositories      |
        | top     | example-org/top   |
        | base    | example-org/base  |
        | apart   | example-org/apart |

    Scenario: A package that no repository releases
      When I ask what a wave of "nothing" looks at
      Then it fails
      And stderr mentions "no repository here releases nothing"
      And nothing is printed

    Scenario: A package that two repositories release
      Given the repository "example-org/twin" is the package "base"
      When I ask what a wave of "base" looks at
      Then it fails
      And stderr mentions "example-org/base, example-org/twin all release base"
      And nothing is printed

    Scenario: Another that can't be read holds nothing back
      Given the repository "example-org/apart" can't be read
      When I ask what a wave of "base" looks at
      Then it succeeds
      And it looks at "example-org/base"

    Scenario: One that can't be read may be the one that releases it
      Given the repository "example-org/apart" can't be read
      When I ask what a wave of "apart" looks at
      Then it fails
      And stderr mentions "example-org/apart"
      And nothing is printed

    Scenario Outline: What does not go together
      When I run pubfleet waves with "<options>"
      Then it is a usage error: "<why>"

      Examples:
        | options                                | why                                                                   |
        | --scope base --out x                   | --scope takes no --ready, --only, --wave or --out                     |
        | --scope base --wave x                  | --scope takes no --ready, --only, --wave or --out                     |
        | --next                                 | --next needs --ready DIR                                              |
        | --next --ready ready --only a --wave x | --only and --wave don't go together: a wave's list says what is in it |
