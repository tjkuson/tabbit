# About the draw

Section 36 of the [WUDC constitution](https://www.worlddebating.org/constitution) settles most of
the draw of a preliminary British Parliamentary round. It leaves three things to the tab: which
teams are pulled up when several could be, what counts as even, and how to choose between draws that
are equally good. The [draw rules](../reference/draws.md) state the result in full.

## Pull-ups go to the teams pulled up least

A team that is pulled up debates teams on more points than it has, so pull-ups should be shared out.
The constitution lets the tab pull up the teams that have been pulled up least (36.2.6A), and puts
that ahead of keeping positions even (36.2.7.1). Tabbit always does so. Keeping positions even only
decides between tied teams, which are on the same team points with the same number of pull-ups.

## Keeping positions even comes before chance

The constitution says that the teams pulled up are chosen at random (36.2.3), and lets the tab vary
the choice to keep positions even (36.2.6). Tabbit leaves out every choice that would make the draw
less even than it could be, and gives the choices that remain the same chance.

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

The four teams on 5 points are tied, and two of them join the teams on 6 points. Wherever two teams
in a debate need the same position, one of them has to repeat a position instead. If Manchester and
Imperial went up, four teams would repeat a position. With any other two, only two teams would. So
Manchester and Imperial do not go up together, and each of the other five pairs has one chance in
five.

This means that tied teams do not always have the same chance of going up. Oxford and Zagreb are
each in three of the five pairs, and Manchester and Imperial in two.

## What counts as even

The cost of a draw is the total for all of its teams, so a draw can make one team's positions less
even if that makes other teams' positions more even by more. To weigh against that, the cost rises
faster the less even a team's positions get. Leaving one team's positions very uneven costs more
than leaving several teams' positions slightly uneven.

The cost measures how uneven a team's positions are now, not how even they could still become. A
team cannot know which bracket it will be in later, so each draw makes positions as even as it can.

## Pull-ups are chosen before debates

Tabbit first chooses which tied teams are pulled up, and then forms the debates of each bracket. If
it chose between whole draws instead, a tied team's chance of going up would also depend on how many
ways the debates could then be formed.

## Why the draws are counted

The usual way to find positions at the lowest total cost is the
[Hungarian algorithm](https://en.wikipedia.org/wiki/Hungarian_algorithm). It returns one of the most
even draws, and which one depends on the order of its input. Shuffling the input does not give each
of them the same chance.

Tabbit counts the choices instead, and a random number below the count picks one. It solves a
[transportation problem](<https://en.wikipedia.org/wiki/Transportation_theory_(mathematics)>) to
find the positions that each team can have in a most even draw.
[Hall's marriage theorem](https://en.wikipedia.org/wiki/Hall%27s_marriage_theorem) then says which
choices of pulled-up teams allow one.
