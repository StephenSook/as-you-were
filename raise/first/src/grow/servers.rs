//! Servers by chance, each with many crashes in a row: what a plan owes to every one of them, whatever its memory looks like.
//! The seed is fixed, so what is red once is red again.
use super::*;

const MIB: u64 = 1 << 20;
const GIB: u64 = 1 << 30;
const SERVERS: usize = 400;
const CRASHES: u32 = 30;

/// Numbers by chance (xorshift64*).
struct Chance(u64);

impl Chance {
    fn below(&mut self, most: u64) -> u64 {
        self.0 ^= self.0 << 13;
        self.0 ^= self.0 >> 7;
        self.0 ^= self.0 << 17;
        (self.0.wrapping_mul(0x2545_f491_4f6c_dd1d) >> 11) % most
    }

    fn within(&mut self, least: u64, most: u64) -> u64 {
        least + self.below(most - least + 1)
    }
}

#[derive(Debug)]
struct Server {
    /// What the first Linux had. The kept region is no memory for any Linux.
    first: Vec<Span>,
    firmware: Vec<Span>,
    kept: [Span; 1],
    used: Vec<Area>,
    place: Span,
    low: Span,
    /// Linux takes memory in blocks of 2 GiB on a computer with that much of it, and in a virtual one in smaller ones too.
    virtual_one: bool,
}

fn span(at: u64, bytes: u64) -> Span {
    Span { at, bytes }
}

/// A small one has little more memory than the kept region and two places.
fn server(chance: &mut Chance, small: bool) -> Server {
    let mut first = vec![span(0x1000, 0x9_f000)];
    let mut firmware = vec![span(0xfeff_c000, 0x4000)];
    // Below 4 GiB: up to three pieces of the firmware's in it, and one behind it.
    let end = chance.within(1500, if small { 2500 } else { 3500 }) * MIB + chance.below(256) * PAGE;
    let mut at = MIB;
    for _ in 0..chance.below(4) {
        let piece = span(at + chance.within(1, 1000) * MIB + chance.below(256) * PAGE, chance.within(1, 4096) * PAGE);
        if piece.end() + MIB < end {
            first.push(span(at, piece.at - at));
            firmware.push(piece);
            at = piece.end();
        }
    }
    first.push(span(at, end - at));
    firmware.push(span(end, chance.within(1, 64) * PAGE));
    let below = first.iter().rev().find(|span| span.bytes > 300 * MIB).map_or(end, Span::end);
    let low = span((below - LOW) / LOW_ALIGN * LOW_ALIGN, LOW);

    // Above: a kept region, somewhere at the begin.
    let gib = [(8, 40), (50, 80), (80, 300)][chance.below(3) as usize];
    let gib = chance.within(gib.0, gib.1);
    let odd = if chance.below(4) == 0 { chance.below(4096) * PAGE } else { 0 };
    let mut top = BELOW_4G + gib * GIB + chance.below(8) * 128 * MIB + odd;
    let mut second = chance.within(4, 23) * 128 * MIB - chance.below(2) * 64 * MIB;
    let begin = BELOW_4G + chance.below(3) * GIB;
    let mut kept = span(begin, chance.within(1, gib / 3) * GIB);
    if small {
        second = chance.within(24, 36) * 64 * MIB;
        kept = span(BELOW_4G, chance.within(1, 3) * GIB);
        top = kept.end() + second + (320 + 64 * chance.below(12)) * MIB;
    }
    first.extend([span(BELOW_4G, kept.at - BELOW_4G), span(kept.end(), top - kept.end())]);
    // The kernel takes the highest place that nothing is in. The piece behind the kept one is always large enough for it.
    let place = span((top - second) / LOW_ALIGN * LOW_ALIGN - chance.below(20) * LOW_ALIGN, second);

    let mut used = Vec::new();
    for _ in 0..chance.below(12) {
        let piece = first[chance.within(1, first.len() as u64 - 1) as usize];
        let page = span(piece.at + chance.below(piece.bytes / PAGE + 1) * PAGE, chance.within(1, 3) * PAGE);
        if page.end() < piece.end() && !page.touches(&place) && !page.touches(&low) {
            used.push(Area { at: page.at, bytes: page.bytes, what: "table of devices".into() });
        }
    }
    Server { first: join(first), firmware, kept: [kept], used, place, low, virtual_one: chance.below(2) == 0 }
}

/// The size of the blocks in which a Linux takes memory that woke in a place with this end (probe_memory_block_size in
/// arch/x86/mm/init_64.c).
fn size(end: u64, virtual_one: bool) -> u64 {
    let fits = |size: &u64| !virtual_one || end.is_multiple_of(*size);
    let large = || [2048 * MIB, 1024 * MIB, 512 * MIB, 256 * MIB].into_iter().find(fits);
    if end < SMALL_BLOCKS { 128 * MIB } else { large().unwrap_or(128 * MIB) }
}

fn bytes(all: &[Span]) -> u64 {
    all.iter().map(|span| span.bytes).sum()
}

/// What happened on all of them: the cases for which this is made have to come up, or a green result says nothing.
#[derive(Debug, Default)]
struct Met {
    plans: u32,
    in_large_blocks: u32,
    /// A block is whole again with what an earlier Linux had left in it.
    whole_again: u32,
    /// The low part comes out of what an earlier Linux had left.
    low_of_spare: u32,
    /// The low part is whole blocks and a piece beside them that stays away.
    low_beside: u32,
    without_a_place: u32,
}

/// The crashes of one server, until there is no place for the next Linux. What is wrong with a plan is an error.
fn crashes(server: &Server, chance: &mut Chance, met: &mut Met) -> Result<(), String> {
    let Server { first, firmware, kept, .. } = server;
    let (mut place, mut low, second) = (server.place, Some(server.low), server.place.bytes);
    let (mut has, mut spare, mut list, mut named) = (first.clone(), Vec::new(), None, 0);
    for crash in 1..=CRASHES {
        let size = size(place.end(), server.virtual_one);
        // Devices give back some of it when their driver comes, and not each time the same.
        let used: Vec<Area> = server.used.iter().filter(|_| chance.below(4) > 0).cloned().collect();
        let next = join(low.into_iter().chain([place]).collect());
        let own =
            join(low.into_iter().chain([span(place.at + LIST, place.bytes - LIST), span(0x1000, 0x9_f000)]).collect());
        let dead = without(&without(&has, &next), &[span(0, MIB)]);
        let names = firmware.iter().chain(&own).map(|span| (*span, "a name".to_owned()));
        let behind = own.iter().map(Span::end).filter(|end| *end > MIB);
        let behind = behind.map(|end| (span(end, end.next_multiple_of(64 * MIB) - end), NOBODY.to_owned()));
        let named_now: Vec<_> = names.chain(behind.filter(|(span, _)| span.bytes > 0)).collect();
        let plan = plan(&Known {
            size,
            own: &own.iter().flat_map(|span| span.at / size..span.end().div_ceil(size)).collect(),
            dead: &dead,
            named: &named_now,
            kept,
            used: &used,
            spare: &spare,
            list,
            second,
        })?;

        let blocks: Vec<Span> = plan.blocks.iter().map(|block| span(block.at, size)).collect();
        let nexts: Vec<Span> = plan.place.iter().chain(&plan.low).copied().collect();
        let frees = join(plan.left.iter().flat_map(|left| left.free.clone()).collect());
        let in_use = join(used.iter().map(|area| span(area.at, area.bytes)).collect());
        let names = |nobody: bool| {
            join(named_now.iter().filter(|(_, name)| nobody || name != NOBODY).map(|(span, _)| *span).collect())
        };
        for (what, some, others) in [
            ("a block has something with a name in it", &blocks, names(true)),
            ("a block has kept memory in it", &blocks, kept.to_vec()),
            ("the next place has something with a name in it", &nexts, names(true)),
            ("the next place has kept memory in it", &nexts, kept.to_vec()),
            ("devices use the next place", &nexts, in_use.clone()),
            ("a block is given to this Linux and to the next one", &nexts, join(blocks.clone())),
            ("free is what has a name", &frees, names(false)),
            ("free is what is kept", &frees, kept.to_vec()),
            ("free is what devices use", &frees, in_use.clone()),
            ("free is what is taken", &frees, plan.taken()),
        ] {
            if let Some(both) = common(some, &others).first() {
                return Err(format!("{crash}: {what}: {both:x?}"));
            }
        }
        if let Some(block) = plan.blocks.iter().find(|block| block.holes != common(&[span(block.at, size)], &in_use)) {
            return Err(format!("{crash}: devices use something else in {block:x?}"));
        }
        if let (Ok(place), Some(low)) = (&plan.place, &plan.low)
            && (place.touches(low) || low.end() > BELOW_4G)
        {
            return Err(format!("{crash}: {low:x?} is no low part for {place:x?}"));
        }
        if plan.place.is_ok() && bytes(&nexts) < second {
            return Err(format!("{crash}: the next place is too small: {nexts:x?}"));
        }

        met.plans += 1;
        met.in_large_blocks += u32::from(size > 128 * MIB);
        met.whole_again += u32::from(!common(&blocks, &spare).is_empty());
        met.low_of_spare += u32::from(!common(plan.low.as_slice(), &spare).is_empty());
        let in_blocks = |low: &Span| low.at.is_multiple_of(size) && low.bytes.is_multiple_of(size);
        met.low_beside += u32::from(plan.low.iter().any(|low| low.bytes > LOW && !in_blocks(low)));

        // As raise/arm writes it down.
        named += plan.left.iter().map(|left| left.bytes).sum::<u64>();
        named = named
            .checked_sub(bytes(&common(&spare, &plan.taken())))
            .ok_or(format!("{crash}: more comes back than was left"))?;
        has = join(blocks.into_iter().chain(own).collect());
        let all = join(has.iter().chain(&nexts).copied().collect());
        let missing = bytes(&without(first, &all));
        if missing.abs_diff(named) >= 2 * MIB {
            return Err(format!("{crash}: {} MiB stay away, and {} are named", missing / MIB, named / MIB));
        }
        spare = join(without(&spare, &all).into_iter().chain(frees).collect());
        if let Some(more) = without(&join(all.into_iter().chain(spare.iter().copied()).collect()), first).first() {
            return Err(format!("{crash}: the first Linux had no memory at {more:x?}"));
        }
        list = Some(place.at);
        let Ok(found) = plan.place else {
            met.without_a_place += 1;
            return Ok(());
        };
        (place, low) = (found, plan.low);
    }
    Ok(())
}

/// Many servers, and what happened on them.
fn all(seed: u64, small: bool) -> Met {
    let (mut chance, mut met, mut wrong) = (Chance(seed), Met::default(), Vec::new());
    for number in 0..SERVERS {
        let server = server(&mut chance, small);
        if let Err(why) = crashes(&server, &mut chance, &mut met) {
            wrong.push(format!("server {number}, crash {why}\n{server:x?}"));
        }
    }
    println!("{met:?}");
    assert!(wrong.is_empty(), "{} of {SERVERS} servers, the first one: {}", wrong.len(), wrong[0]);
    met
}

#[test]
fn whatever_the_memory_is_a_plan_gives_nothing_twice_and_names_what_stays_away() {
    let met = all(0x9e37_79b9_7f4a_7c15, false);
    // All that this is about came up often enough.
    assert!(met.plans > 10_000 && met.in_large_blocks > 2_000, "{met:?}");
    assert!(met.whole_again > 200 && met.low_of_spare > 200, "{met:?}");
    assert!(met.without_a_place < 20, "{met:?}");
}

#[test]
fn a_small_server_too() {
    let met = all(0x2545_f491_4f6c_dd1d, true);
    assert!(met.plans > 1_000 && met.low_beside > 100, "{met:?}");
}
