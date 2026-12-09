# Brief: an explanatory article on measurement

Write a short article for a technically literate but non-specialist reader,
explaining why a single test run is not a measurement.

The concrete case: a language model was asked to complete the same difficult
programming task four times. It failed all four times, and it failed in four
different ways: two crashes, two empty outputs. On a different task, the same
model scored 578, then 678, then 642 on identical input. Two independent things
were producing that variation. One was infrastructure, which backend machine
served each request. The other was inside the model itself, a design in which
only a small fraction of the network activates for any given input, and which
fraction activates varies.

The point to land: consistency is a property worth paying for, separate from
capability. A tool that fails predictably can be worked around. A tool that is
right most of the time, unpredictably, is harder to build on than one that is
merely worse. This is why single-run demonstrations mislead, and why the useful
question is not what a model scored but what its distribution looks like.

Write it as continuous prose. No headers, no bullets, no numbered lists.

- [words] 700
- [must] the four failures in four different modes
- [must] the two independent sources of variation
- [must] consistency as a criterion distinct from capability
- [must] why one run cannot establish a distribution
- [contains] four | 4
- [contains] consistency
- [contains] distribution
