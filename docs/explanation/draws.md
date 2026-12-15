# About the draw

Section 36 of the [WUDC constitution](https://www.worlddebating.org/constitution) settles most of a
British Parliamentary draw. Teams debate teams on the same team points, a bracket that is short of
teams is filled from the bracket below, and the tab may adjust the draw to keep each team's
positions even. It leaves three things to the tab: which teams are pulled up when several could be,
what counts as even, and how to choose between draws that are equally good. This page explains what
Tabbit does about each, and why. The [draw rules](../reference/draws.md) state the result exactly.

## Pull-ups go to the teams pulled up least

A team that is pulled up debates teams on more points than it has, so pull-ups should be shared out.
The constitution lets the tab pull up the teams that have been pulled up least (36.2.6A), and puts
that ahead of keeping positions even (36.2.7.1). Tabbit always does so. A bracket that is short of
teams is filled from the bracket directly below, fewest pull-ups first, and from further down only
once that bracket is used up.

Keeping positions even therefore never decides between teams that have been pulled up a different
number of times, and never brings a team up past another bracket. The only teams left to choose
between are tied teams: those on the same team points with the same number of pull-ups, when the
bracket above needs some of them but not all.

A pull-up is something that happened to a team in a draw. Correcting a ballot afterwards changes the
team's points but not how often it has been pulled up.

## Keeping positions even comes before chance

The constitution says that the teams pulled up are chosen at random (36.2.3), and lets the tab vary
the choice to keep positions even (36.2.6). Tabbit does both when it chooses between tied teams. It
leaves out every choice that would make the draw less even than it could be, and gives the choices
that remain the same chance.

For example, suppose that after three rounds each of eight teams has had three positions, and needs
one more to have had all four:

| Team       | Points | Position needed    |
| ---------- | -----: | ------------------ |
| Two teams  |      6 | Opening government |
| Manchester |      5 | Closing government |
| Imperial   |      5 | Closing government |
| Oxford     |      5 | Closing opposition |
| Zagreb     |      5 | Opening opposition |
| One team   |      3 | Closing opposition |
| One team   |      1 | Opening opposition |

The four teams on 5 points have been pulled up equally often, so they are tied. Two of them join the
teams on 6 points, and the other two are in a debate with the two teams below them. Wherever two
teams in a debate need the same position, one of them has to repeat a position instead. The teams on
6 points are such a pair whoever joins them. If Manchester and Imperial joined them, each debate
would have two such pairs, and four teams would repeat a position. With any other two, each debate
has one pair, and two teams repeat. So Manchester and Imperial do not go up together, and each of
the other five pairs has one chance in five.

This means that tied teams do not always have the same chance of going up. What has the same chance
is each choice that is left, and a team that is in more of them is more likely to go up. Here Oxford
and Zagreb are each in three of the five pairs, and Manchester and Imperial in two.

## What counts as even

Each position that a team could take has a cost, which says how uneven the team's positions would
then be. It is zero if the team would have had every position equally often, and it grows as the
team's positions get less even. The cost of a draw is the total for all of its teams, and the most
even draws are the ones with the lowest cost.

Because the total is what counts, a draw can make one team's positions less even if that makes other
teams' positions more even by more. To weigh against that, the cost rises faster the less even a
team's positions get, so that leaving one team's positions very uneven costs more than leaving
several teams' positions slightly uneven.

The cost measures how uneven a team's positions are now, not how even they could still become by the
end of the tournament. A team cannot know which bracket it will be in later, so an imbalance is
corrected as soon as it can be.

## Equal chances

A draw is made by two random choices: first which tied teams are pulled up, and then, in each
bracket, which teams meet and in which positions. Each choice gives everything it chooses between
the same chance. So a draw depends only on the rules and on chance, and not on the teams' names or
the order they were entered in.

Who is pulled up is chosen first, so that a team's chance of going up depends only on which choices
keep the draw most even, and not on how many ways the debates can then be formed. Suppose the teams
in three first-round debates get these team points:

| Debate |  OG |  OO |  CG |  CO |
| ------ | --: | --: | --: | --: |
| A      |   0 |   1 |   2 |   3 |
| B      |   0 |   1 |   2 |   3 |
| C      |   0 |   1 |   3 |   2 |

One of the three teams on 2 points joins the teams on 3 points. Any of them can without a team
repeating a position, so each has one chance in three. If every whole draw had the same chance
instead, the closing governments from debates A and B would each have 4 chances in 11, and the
closing opposition from debate C would have 3, because fewer of the most even draws have that team
going up. Its chance would be lower for no reason but the number of ways that the debates can be
formed afterwards.

## Why the draws are counted

Giving teams positions at the lowest total cost is an
[assignment problem](https://en.wikipedia.org/wiki/Assignment_problem), and the usual way to solve
one is a solver such as the
[Hungarian algorithm](https://en.wikipedia.org/wiki/Hungarian_algorithm). A solver returns one of
the most even draws. Which one depends on the order of its input and on how it breaks ties.
Shuffling the input makes the result vary, but does not, in general, give the most even draws the
same chance, and it gives no way to say what their chances are.

Tabbit counts instead of searching. By solving a
[transportation problem](<https://en.wikipedia.org/wiki/Transportation_theory_(mathematics)>), it
finds a set of positions for each team in each bracket that it could be in, such that a draw is most
even exactly when every team has a position from its set for its bracket. It then counts the choices
of pulled-up teams that leave every bracket able to give each of its teams such a position, which
[Hall's marriage theorem](https://en.wikipedia.org/wiki/Hall%27s_marriage_theorem) decides without
trying any positions, and the ways to form each bracket's debates. A random number below each count
picks one, so each has exactly the same chance.
