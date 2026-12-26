# SPDX-License-Identifier: Apache-2.0
"""Puts an old way back into the worker's measure.rs: measure_old.py <file> <1 to 4>.

  1  what is not heard yet is told as no region        3  any failure says that there is no region
  2  and is promised as the configuration says         4  without a thread the module is asked once all the same"""
import sys
p,which=sys.argv[1],sys.argv[2]; t=open(p,newline='').read(); nl='\r\n' if '\r\n' in t else '\n'
P={'1':[("            return (total, total, Some(0));","            return (total, memory_in_use(meminfo), memory_reclaimable(meminfo));")],
'2':[("Kept::Region(_) | Kept::NotHeard if !written","Kept::Region(_) if !written")],
'3':[("            _ => None,","            _ => Some(None),")],
'4':[("    ask: impl Fn() -> bool + Send + 'static,","    ask: impl Fn() -> bool + Clone + Send + 'static,"),
("    let asks = start(Box::new(move || {","    let once = ask.clone();"+nl+"    let asks = start(Box::new(move || {"),
("        Err(error) => tracing::warn!(\n            %error,\n            \"the host module is not asked for its kept region, so this worker takes no new machine until it is started again\"\n        ),".replace('\n',nl),
 "        Err(error) => {\n            tracing::warn!(%error, \"the host module is asked for its kept region once and not again\");\n            once();\n        }".replace('\n',nl))]}
for k in which:
    for a,b in P[k]:
        assert t.count(a)==1,(k,t.count(a),a); t=t.replace(a,b)
open(p,'w',newline='').write(t)
