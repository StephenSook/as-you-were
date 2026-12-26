//! The network of a virtax server in its second Linux.
//!
//! virtax' worker keeps its devices, taps, programs and maps when it only starts again, and takes them over. A crash
//! takes them all. This makes them again, with virtax' own code, so that the worker finds what it would find after a
//! mere restart. docs/NETWORK-OBJECTS.md is the list.

pub mod flows;
pub mod follow;
pub mod ground;
pub mod hash;
pub mod known;
pub mod last;
pub mod left;
pub mod living;
pub mod nat;
pub mod nudge;
pub mod rows;
pub mod shape;
pub mod tables;
pub mod taps;
