import subprocess, sys, os, re
# mutate5.py <tree>/virtax <n>...: breaks one guard at a time and runs the tests; the control is number 0.
base='worker/bin/src/'
M=[('control: nothing changed', None, None, None),
 ('pass hands out work for a machine left alone', 'work.rs', 'if let Some(why) = self.raised.alone.get(&id) {', 'if let Some(why) = self.raised.alone.get(&id).filter(|_| false) {'),
 ('the last step does not read the file', 'work/raised.rs', 'match records.entry(id) {\n            Ok(entry) => Some(refusal', 'match records.entry(id) {\n            Ok(_) if !id.0.is_empty() => None,\n            Ok(entry) => Some(refusal'),
 ('a waiting monitor is ended', 'work.rs', 'if self.shared.not_started(&id).is_some() =>', 'if self.shared.not_started(&id).is_none() && self.shared.raised.is_none() =>'),
 ('a monitor started for a machine is a spare one', 'work.rs', 'Ok(Holding::Nothing) if self.shared.brings_back_at(&socket) =>', 'Ok(Holding::Nothing) if self.shared.brings_back_at(&socket) && socket.as_os_str().is_empty() =>'),
 ('a lost socket is not looked for', 'work/raised.rs', '(flags & LISTENS != 0 && at.starts_with(folder) && !at.exists())', '(flags & LISTENS != 0 && at.starts_with(folder) && at.as_os_str().is_empty())'),
 ('the disks are let go', 'work.rs', '                    .alone\n                    .keys()\n', '                    .alone\n                    .keys()\n                    .take(0)\n'),
 ('a reset counts for the same boot', 'work/raised.rs', 'Entry::Read(record) => record.boot != records.boot,\n', 'Entry::Read(_) => true,\n'),
 ('a stop always frees', 'work/raised.rs', 'let free = entry.until() == Until::Stop || was_reset;', 'let free = was_reset || !was_reset;'),
 ('memory is not compared', 'work/raised.rs', '        same_memory(\n            &self.raised.had,', '        if self.passes.load(std::sync::atomic::Ordering::SeqCst) > 0 { return Ok(()); }\n        same_memory(\n            &self.raised.had,'),
 ('the boot is not compared', 'work/raised.rs', 'if record.boot != records.boot || record.from == record.boot || record.from.is_empty() {', 'if record.from.len() > 99 {'),
 ('it is told not to run here though it may', 'work/raised.rs', 'unsettled || untold.contains(id)', 'unsettled'),
 ('the file stays after a take back', 'work/raised.rs', '                        .not_ended(id)\n                        .and_then(|()| self.take_away(&records, id, entry))', '                        .not_ended(id)'),
 ('the file goes before the stop is agreed', 'work/raised.rs', 'let over = here(id).is_none_or(|machine| machine.phase == Phase::Stopped);', 'let over = here(id).is_none_or(|machine| machine.wanted == Phase::Stopped);'),
 ('an older view lets a strict machine go', 'work/again.rs', '            if !follows {\n', '            if !follows && past.boot.is_empty() {\n'),
 ('while the view is old a strict machine is not said to wait', 'work/again.rs', 'if here.is_some() && (strict', 'if past.boot.is_empty() && here.is_some() && (strict'),
 ('the last step does not read the label', 'work.rs', '            if let Some(why) = self.shared.not_from_disks(id) {', '            if let Some(why) = self.shared.not_from_disks(id).filter(|_| false) {'),
 ('the first step does not read the label', 'work.rs', 'false => self.shared.not_from_disks(id),', 'false => self.shared.not_started(id),'),
 ('an older view ends a machine that runs', 'work/raised.rs', '                    if !follows {\n                        alone.insert(id.clone(), format!("it runs', '                    if !follows && id.0.is_empty() {\n                        alone.insert(id.clone(), format!("it runs'),
 ('an older view takes the file', 'work/raised.rs', '            if !follows {\n                let why', '            if !follows && id.0.is_empty() {\n                let why'),
 ('an older view ends a machine while the files do not read', 'work/raised.rs', '            if !follows {\n                let runs', '            if !follows && node.0.is_empty() {\n                let runs'),
 ('a machine elsewhere is told', 'work/raised.rs', 'if here(id).is_some() || self.slots', 'if !why.is_empty() || self.slots'),
 ('a machine that moves here is held', 'work/again.rs', 'if arrives(here) && !arriving {', 'if arrives(here) && !arriving && past.boot.is_empty() {'),
 ('a strict machine that moved here says it was started again', 'work/again.rs', 'if !ended.strict\n', 'if !ended.why.is_empty()\n'),
 ('nothing is looked back at', 'work/again.rs', 'if past.boot != records.boot() {', 'if past.boot != records.boot() && past.boot.len() > 99 {'),
 ('one that does not read counts as this Linux', 'work/again.rs', '                Past::default()\n            });', '                Past { boot: records.boot().to_owned(), ..Past::default() }\n            });'),
 ('a stop does not free', 'work/again.rs', 'if stopped && here.phase == Phase::Stopped {', 'if stopped && here.phase == Phase::Stopped && past.boot.is_empty() {'),
 ('a stop is forgotten by a quick start', 'work/again.rs', 'let stopped = ended.stopped || here', 'let stopped = here'),
 ('taking the label away frees', 'work/again.rs', 'let strict = ended.strict || self.shared.parts.cluster.kept_strictly(&id);\n            let arriving', 'let strict = self.shared.parts.cluster.kept_strictly(&id);\n            let arriving'),
 ('the text does not outlive a change of phase', 'work/protection.rs', '                waiting::found(id);\n', ''),
 ('the text outlives a start by a person', 'work/again.rs', 'if same == Some(false) || (same.is_none() && !looking) {', 'if same.is_none() && looking && !looking {'),
 ('a machine that came back is taken for ended', 'work/raised.rs', '                        .not_ended(id)\n                        .and_then(|()| self.take_away(&records, id, entry))', '                        .take_away(&records, id, entry)'),
 ('a machine without a disk does not wait for the view', 'work.rs', '            self.shared.view_follows(id).await?;', '            if !volumes.is_empty() { self.shared.view_follows(id).await?; }'),
 ('no start waits for the view', 'work.rs', '            self.shared.view_follows(id).await?;', ''),
 ('a monitor that starts after the worker is not looked for', 'work/raised.rs', 'look_at.extend(self.brought_back_since(all.as_ref()));', 'look_at.extend(self.brought_back_since(all.as_ref()).into_iter().take(0));'),
 ('the reason of an earlier end is told', 'work/again.rs', '(last.boot == boot && !said.is_empty())', '(!last.boot.is_empty() && !said.is_empty())'),
 ('nothing is shown', 'work/protection.rs', '        waiting::says(id, waiting::Source::Unprotected, why);\n', ''),
 ('it is shown for ever', 'work/protection.rs', '        let Some(why) = why else {\n            waiting::over(id, waiting::Source::Unprotected);\n', '        let Some(why) = why else {\n'),
 ('a vmm that does not say counts as protected', 'work/protection.rs', '        Err(status) => Err(format!("its vmm does not say: {}", status.message())),', '        Err(_) => Ok(Vec::new()),'),
 ('a strict machine is started like any other', 'work/protection.rs', 'if none_here || wanted.arriving', 'if !none_here || wanted.arriving'),
 ('a strict machine is kept as far as it can be', 'work/protection.rs', 'or_unprotected: false,', 'or_unprotected: true,'),
 ('a host that keeps nothing starts a strict machine', 'work/protection.rs', '(None, _) => Err(not_started("this server keeps no machine")),', '(None, _) => Ok(None),'),
 ('a strict machine is not started held', 'work.rs', 'paused: (strictly.is_some() || wanted.wanted == Phase::Paused)', 'paused: (wanted.wanted == Phase::Paused)'),
 ('it is let run without a look', 'work/protection.rs', '        looked.map_err(|why| not_started(&why))?;\n        if wanted', '        let _ = looked;\n        if wanted'),
 ('what it lacks once it runs is not looked at', 'work/protection.rs', '                    (Phase::Running, false) => {\n                        protected(keeps, socket, true, until).await.map(|()| busy)\n                    }', '                    (Phase::Running, false) => Ok(busy),'),
 ('one look is enough', 'work/protection.rs', 'if since.elapsed() >= steady {', 'if since.elapsed() >= steady.min(Duration::ZERO) {'),
 ('the refusal has no reason', 'work/protection.rs', 'true => not_started(&why),\n        false', 'true => not_started(""),\n        false'),
 ('what it lacked is not kept for the next Linux', 'work/protection.rs', '                unprotected.insert(id.clone(), why);', '                let _ = why;'),
 ('what it lacked is not told after a new start', 'work/again.rs', 'format!("{why}; it was {}", &says[at..])', 'format!("{why}{}", &says[says.len() + 0 * at..])'),
 ('a machine that is elsewhere runs on', 'work.rs', '                    && !self.raised.elsewhere.contains_key(*id)\n', ''),
 ('where it belongs is decided in an older view', 'work/raised.rs', '                    Ok(()) if !follows => {', '                    Ok(()) if !follows && id.0.is_empty() => {'),
 ('one that its vmm ended is started again', 'work.rs', 'match self.may_go_on(id, &wanted).await {', 'match self.protected_since_it_runs(id, &wanted).await {'),
 ('a vmm that died is asked why', 'work/protection.rs', ' || !crate::vmm::listened(&running.socket)', ''),
 ('a stop does not end the wait of one ended for good', 'work/protection.rs', 'Some(running) if wanted.wanted != Phase::Stopped => running.phase,', 'Some(running) => running.phase,'),
 ('what is told goes to the one who asks alone', 'work/written.rs', '    for list in lists.values_mut() {\n        list.fresh', '    for list in lists.values_mut().take(1) {\n        list.fresh'),
 ('what is told is not kept until it is brought', 'work/written.rs', '            Ok(list.told.clone())', '            Ok(std::mem::take(&mut list.told))'),
 ('a call that failed is forgotten', 'work/written.rs', '            list.lost = Some(format!("{error:#}"));', '            let _ = error;'),
 ('one that never began is answered', 'work/written.rs', '            if !lists.contains_key(&target) {\n                bail!("what the machine wrote was not listed for it from its begin on");\n            }\n', '            lists.entry(target).or_default();\n'),
 ('a begin takes the marks from the others', 'work/written.rs', '            ask(memory.as_ref(), &mut lists, &regions)?;\n            lists.insert(target', '            ask(memory.as_ref(), &mut Lists::default(), &regions)?;\n            lists.insert(target'),
 ('pages are told twice', 'work/written.rs', '            Some(last) if run.at <= last.at + last.len => {', '            Some(last) if run.at == last.at && run.len == last.len => {'),
 ('a move that is over keeps its list', 'work.rs', '        self.shared.written.over(id, written::Target::Move);\n', ''),
 ('a machine given up keeps its lists', 'work.rs', '        self.shared.written.forget(id);\n', ''),
 ('a look lets it run in a save', 'work.rs', '                if self.shared.standing.leaves(id, Instant::now()) => {}', '                if self.shared.standing.leaves(id, Instant::now()) && id.0.is_empty() => {}'),
 ('it stands for ever', 'work/standing.rs', 'now.saturating_duration_since(*said) < LEFT)', 'now.saturating_duration_since(*said) < LEFT * 1000)'),
 ('two saves at a time', 'work/standing.rs', '            return None;\n        }\n        saves.begun', '            tracing::debug!("two");\n        }\n        saves.begun'),
 ('a save that went quiet counts', 'work/standing.rs', '            _ => false,\n        }\n    }\n\n    /// The save has let', '            _ => true,\n        }\n    }\n\n    /// The save has let'),
 ('it is said to be paused', 'work.rs', 'if phase == Phase::Paused && !self.shared.standing.holds(id, Instant::now()) {', 'if phase == Phase::Paused {'),
 ('a record for good is dropped while the machine runs', 'work/again.rs', 'if there && !ended.for_good {', 'if there {'),
 ('one that is over for good runs on', 'work/protection.rs', 'over.filter(|_| wanted.arriving.is_none())', 'over.filter(|_| wanted.arriving.is_none() && id.0.is_empty())'),
 ('a file written anew as it goes is not looked at', 'work/raised.rs', 'if records.read(id, &aside).is_ok_and(|entry| entry == *judged) {', 'if records.read(id, &aside).is_ok() {'),
 ('a file half taken away is no file', 'work/raised.rs', 'Some(ASIDE) => self.put_back(&id).map_err(failed)?,', 'Some(ASIDE) => continue,'),
 ('an old copy takes the place of a newer file', 'work/raised.rs', 'match std::fs::hard_link(&aside, self.file(id)) {', 'match std::fs::copy(&aside, self.file(id)).map(|_| ()) {'),
 ('one that was over as it arrived is let go', 'work/again.rs', 'ended.arriving = Some(ended.for_good && machine.is_some_and(arrives));', 'ended.arriving = Some(false);'),
 ('a record of an earlier stay holds the machine', 'work/again.rs', 'let arriving = ended.arriving == Some(true) && arrives(here);', 'let arriving = arrives(here);'),
 ('a strict start is not gone on with', 'work/protection.rs', '        self.ended_for_good(id, wanted).await?;\n        self.protected_since_it_runs(id, wanted, None).await', '        self.ended_for_good(id, wanted).await'),
 ('it is not written that a strict start ended', 'work/protection.rs', '        self.shared.strict_start_ends(id);\n        Ok(Some(busy))', '        Ok(Some(busy))'),
 ('a machine that is not taken back is said to run', 'work.rs', 'runs::opening(&self.shared.runs, &id, true);\n                }\n                runs::found', '}\n                runs::found'),
 ('one folder is enough for a strict start', 'work/protection.rs', '(Some(keeps), Some(_)) => Ok(Some(keeps.clone())),', '(Some(keeps), _) => Ok(Some(keeps.clone())),'),
 ('a monitor without its file counts as gone', 'work.rs', 'if let Some(why) = self.shared.without_file(&running.socket) {', 'if let Some(why) = self.shared.without_file(&running.socket).filter(|_| false) {'),
 ('a look over the files takes it for gone', 'work/raised.rs', '            || self.shared.without_file(&running.socket).is_some()\n', ''),
 ('the cluster does not hear why', 'work/raised.rs', '                waiting::says(id, waiting::Source::Raised, why.clone());\n', '')]
M.append(('a strict start is not written down as begun','work.rs','true => self.shared.strict_start_begins(id)?,','true => self.shared.strict_start_ends(id),'))
M.append(('a machine that came back is told of a fault','work/protection.rs','self.after_a_crash && (!host.is_empty()','self.after_a_crash && false && (!host.is_empty()'))
M.append(('all that it was told is told again after the next end','work/again.rs','let at = says.find(UNPROTECTED).unwrap_or(0);','let at = says.find(UNPROTECTED).unwrap_or(0) * 0;'))
R='work/raised.rs'
M.append(('one that may still run is said to be stopped',R,'            if free\n                && !may_come\n','            if !may_come\n'))
M.append(('one that may come yet is said to be stopped',R,'            if free\n                && !may_come\n','            if free\n'))
M.append(('one that is wanted otherwise is said to be stopped',R,'machine.phase == machine.wanted\n        && ',''))
M.append(('one on its way here is said to be stopped',R,'Phase::Running | Phase::Paused)\n        && machine.arriving.is_none()','Phase::Running | Phase::Paused)'))
M.append(('it goes with the memory of another',R,'                && shares_no_memory(&lock(&self.shared.held), id)\n',''))
M.append(('it is forgotten while its stop is under way',R,'if self.raised.ended.contains(id)\n                    && let Some(why)','if false\n                    && let Some(why)'))
M.append(('who stopped it is told that it ended',R,'if self.raised.ended.contains(id)\n                            && state',"if state"))
M.append(('it is stopped and does not say why',R,'                            waiting::says(id, waiting::Source::Raised, lost(&node, &not_back));\n',''))
M.append(('the text says it as if it held here',R,'                            waiting::says(id, waiting::Source::Raised, lost(&node, &not_back));\n                            waiting::forget(id);\n','                            waiting::says(id, waiting::Source::Raised, lost(&node, &not_back));\n'))
A='work/again.rs'; P='work/protection.rs'; W='work.rs'
M.append(('the server is not asked before a strict start',P,'        if !lacks.is_empty() {\n            let why = not_started','        if !lacks.is_empty() && false {\n            let why = not_started'))
M.append(('a strict start that waits for its server is given up',W,'if self.shared.waits_for_its_host(id) {','if self.shared.waits_for_its_host(id) && false {'))
M.append(('what the server lacks is not shown',P,'Ok(lacks) if lacks.is_empty() && host.is_empty() => None,','Ok(lacks) if lacks.is_empty() => None,'))
M.append(('a lost answer counts as not run',P,'                Ok(Holding::Machine(_, Phase::Paused, ..)) => {\n                    return Err(refused','                _ if until > Instant::now() => {\n                    return Err(refused'))
M.append(('a start gone on with has no end',P,'let until = keeps.as_ref().map(|keeps| Instant::now() + keeps.within);','let until = keeps.as_ref().map(|keeps| Instant::now() + keeps.within * 1000);'))
M.append(('a start that is over is written down once',P,'self.start_unsaid.store(why.is_some(), Ordering::Relaxed);','self.start_unsaid.store(false, Ordering::Relaxed);'))
M.append(('a start that is not written down begins',P,'            Some(why) => {\n                // It may be there','            Some(_) if !id.0.is_empty() => Ok(()),\n            Some(why) => {\n                // It may be there'))
M.append(('an older view settles whether it arrives',A,'if follows && ended.arriving.is_none() {','if ended.arriving.is_none() {'))
M.append(('giving up ends the vmm of another machine',W,'            && holds != *id\n','            && holds != *id && false\n'))
M.append(('a look takes another machine for a stop',W,'Ok(Holding::Machine(other, ..)) if self.shared.raised.is_some() => {','Ok(Holding::Machine(other, ..)) if self.shared.raised.is_some() && false => {'))
M.append(('a spare vmm of the worker before is used',W,'Ok(Holding::Nothing) if self.shared.keeps.is_some() => {','Ok(Holding::Nothing) if self.shared.keeps.is_some() && false => {'))
M.append(('a stop ends the vmm before the reset',R,'} else if !free && here(id).is_some() {','} else if !free && here(id).is_some() && false {'))
M.append(('the vmms are asked one after the other',W,'                crate::waiting::found(&id);\n            });\n','                crate::waiting::found(&id);\n            });\n            asked.join_next().await;\n'))
M.append(('a refused machine stays reachable',R,'if let Some(socket) = self.shared.sockets_remove(id) {','if let Some(socket) = None::<PathBuf>.filter(|_| id.0.is_empty()) {'))
M.append(('the reason left for all is not told',R,'why.or_else(|| self.last_said(&record.from))','why.or_else(|| self.last_said(&record.from).filter(|_| false))'))
M.append(('a file of a time to come is taken','second_linux.rs','at <= up + TICK,','at <= up + TICK || true,'))
M.append(('an old file is taken','second_linux.rs','ago <= OLD,','ago <= OLD || true,'))
M.append(('a file of another Linux is taken','second_linux.rs','says.boot == self.boot,','says.boot == self.boot || true,'))
M.append(('the kernel is not asked','second_linux.rs','Ok(lacks) if lacks.is_empty() && !self.is_loaded() => {','Ok(lacks) if lacks.is_empty() && !self.is_loaded() && false => {'))
# The places that have changed since, and what is held by numbers of its own by now.
NEW={
 1:('work.rs','if self.raised.alone.contains_key(&id) {','if self.raised.alone.contains_key(&id) && id.0.is_empty() {'),
 2:(R,'            Ok(entry) => {\n                let state = self.parts.cluster.state();','            Ok(_) if !id.0.is_empty() => None,\n            Ok(entry) => {\n                let state = self.parts.cluster.state();'),
 12:(R,'Ok(()) => match self.give_up_the_file(&records, id, entry, known) {','Ok(()) => match known.and_then(|known| self.not_ended(id, &known)) {'),
 16:('work.rs','            && let Some(why) = self.shared.not_from_disks(id)\n','            && let Some(why) = self.shared.not_from_disks(id).filter(|_| false)\n'),
 21:(R,'            if here(id).is_some()\n                || self.slots','            if !why.is_empty()\n                || self.slots'),
 26:(A,'                && (ended.stopped || ended.said)\n','                && ended.said\n'),
 27:(A,'ended.stopped |= here.wanted == Phase::Stopped;','ended.stopped = here.wanted == Phase::Stopped;'),
 28:(A,'\n            let strict = ended.strict || self.shared.parts.cluster.kept_strictly(id);\n','\n            let strict = self.shared.parts.cluster.kept_strictly(id);\n'),
 31:(R,'Ok(()) => match self.give_up_the_file(&records, id, entry, known) {','Ok(()) => match known.and_then(|known| self.take_away(&records, id, entry, &known)) {'),
 50:(R,'Ok(()) if !view.has_settled(&node, id) => {','Ok(()) if !view.has_settled(&node, id) && id.0.is_empty() => {'),
 75:(P,'        self.shared.strict_start_ends(id, &known);\n        Ok(Some(busy))','        let _ = &known;\n        Ok(Some(busy))'),
 81:('work.rs','true => self.shared.strict_start_begins(id, &known)?,','true => self.shared.strict_start_ends(id, &known),'),
 94:('work.rs','                                if self.shared.waits_for_its_host(id) {','                                if self.shared.waits_for_its_host(id) && false {'),
 103:('work.rs','                if self.shared.keeps.is_some()\n','                if self.shared.keeps.is_some() && false\n'),
}
ELSEWHERE=[13,32,33,52,79,*range(84,93),101,102]
for n,(f,old,new) in NEW.items(): M[n]=(M[n][0],f,old,new)
for n in ELSEWHERE: M[n]=(M[n][0]+' [has a number of its own by now]',None,None,None)
root=sys.argv[1]
if sys.argv[2:]==['patterns']:
    bad=[n for n,(name,f,old,new) in enumerate(M) if f and open(f'{root}/{base}{f}',encoding='utf-8').read().count(old)!=1]
    print(len(M),'entries, patterns that do not fit:',bad); sys.exit(bool(bad))
kept={}
for n in map(int,sys.argv[2:]):
    name,f,old,new=M[n]
    if not f and n: continue
    for p,s in kept.items():
        if open(p).read()!=s: open(p,'w').write(s)
    if f:
        p=f'{root}/{base}{f}'; s=kept.setdefault(p,open(p).read())
        assert s.count(old)==1,(n,name,s.count(old))
        open(p,'w').write(s.replace(old,new))
    log=f"{os.environ['OUT']}/mut-{n}.txt"
    r=subprocess.run(['timeout','900','cargo','test','--locked','-p','virtax-worker','--bin','virtax-worker','--',*os.environ['TESTS'].split()],cwd=root,stdout=open(log,'w'),stderr=subprocess.STDOUT)
    t=open(log).read()
    failed=sorted(set(re.findall(r'^test (\S+) \.\.\. FAILED',t,re.M)))
    res=re.findall(r'^test result.*$',t,re.M)
    print('GUARD',n,name,'| exit',r.returncode,'|',res[0][:70] if res else 'NO RESULT '+' '.join(re.findall(r'^error.*$',t,re.M)[:2]))
    for x in failed: print('     red:',x.split('::')[-1])
    sys.stdout.flush()
