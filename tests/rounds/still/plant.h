/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef PLANT_H
#define PLANT_H

/*
 * What the planted module leaves in kept memory for the program in the second
 * Linux: one page for this head, two pages of addresses, then the marked pages.
 */
#define PLANT_MAGIC 0x31544e414c504157ULL
#define PLANT_PAGES 1000
#define PLANT_LISTS 2
/* So many of the marked pages of the dead Linux are also one area of its own addresses. */
#define PLANT_AREA 8
#define PLANT_SIZE ((1 + PLANT_LISTS + PLANT_PAGES) * 4096UL)

struct plant_head {
	unsigned long long magic;
	unsigned long long seed;
	/* Counts on for as long as the deaf processor runs. */
	unsigned long long beats;
};

/* No page has the same words as another one, so a page in the wrong place is seen too. */
static inline unsigned long long plant_word(unsigned long long seed, unsigned long page, unsigned long word)
{
	unsigned long long x = seed + (page * 512 + word) * 0x9e3779b97f4a7c15ULL;

	x = (x ^ (x >> 30)) * 0xbf58476d1ce4e5b9ULL;
	return x ^ (x >> 27);
}

#endif
