# Limits

In work. What this does not do, and what it costs.

- Zeros written over a page of a shared layer take a page of memory; without a kept region they take none.
- A Linux that starts after a crash does not use a region that has machines' pages in it for new machines. `keep_anew=1` of the module lays it out anew, and those machines are gone then.
