//! Pruned SSA for a verified graph. Keep the original instructions, literals
//! and control flow, and attach a definition to each nonliteral operand.
//! No operation can disappear just because its result is dead.

use super::{End, Error, Graph, Id, IntegerBody, Result, verify::Fact};
use std::collections::{BTreeMap, BTreeSet};

mod ranges;
mod tests;

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
enum Name {
    Parameter(Fact),
    Write(Id, usize),
    Edge(Id, Id),
    Phi(Id, Fact),
}

type Names = BTreeMap<Fact, Name>;
type Inputs = BTreeMap<Id, Name>;

#[derive(Default)]
struct SsaBlock {
    phis: BTreeMap<Fact, Inputs>,
    // One map per instruction, followed by the terminator.
    uses: Vec<Names>,
}

struct Ssa {
    blocks: Vec<SsaBlock>,
    parameters: Names,
    back_edges: BTreeSet<(Id, Id)>,
}

struct Flow {
    predecessors: Vec<BTreeSet<Id>>,
    dominators: Vec<BTreeSet<Id>>,
    // The lowerer gives each successful check and each type refinement
    // its own successor. Its edge definition is available at block entry.
    entry: Vec<Names>,
}

impl Flow {
    fn new(graph: &Graph<'_>, body: &IntegerBody, parameters: usize) -> Result<Self> {
        graph.verify(body, parameters)?;
        let size = graph.blocks.len();
        let mut predecessors = vec![BTreeSet::new(); size];
        let mut entry = vec![Names::new(); size];
        for i in 0..parameters {
            let fact = Fact::parameter(body, i);
            entry[0].insert(fact, Name::Parameter(fact));
        }
        for (from, block) in graph.blocks.iter().enumerate() {
            if let End::Check { failure, .. } = block.end
                && (Some(failure) != graph.replay
                    || !matches!(graph.blocks[failure].end, End::Replay))
            {
                return Err(Error::InvalidEdge(from, failure));
            }
            if let End::Return(result) = block.end
                && result != body.result
            {
                return Err(Error::InvalidUse(from));
            }
            let replay = matches!(block.end, End::Replay);
            if replay != (Some(from) == graph.replay) || (replay && !block.operations.is_empty()) {
                return Err(Error::InvalidUse(from));
            }
            for (to, write) in block.end.edges() {
                if to == 0 || !predecessors[to].insert(from) {
                    return Err(Error::InvalidEdge(from, to));
                }
                if let Some(fact) = write {
                    entry[to].insert(fact, Name::Edge(from, to));
                }
            }
        }
        for (id, preds) in predecessors.iter().enumerate().skip(1) {
            if !entry[id].is_empty() && preds.len() != 1 {
                return Err(Error::InvalidInputs(id));
            }
        }

        let mut dominators = vec![(0..size).collect::<BTreeSet<_>>(); size];
        dominators[0] = BTreeSet::from([0]);
        loop {
            let mut changed = false;
            for (id, preds) in predecessors.iter().enumerate().skip(1) {
                let mut common = dominators[*preds.first().unwrap()].clone();
                for &pred in preds {
                    common.retain(|d| dominators[pred].contains(d));
                }
                common.insert(id);
                if common != dominators[id] {
                    dominators[id] = common;
                    changed = true;
                }
            }
            if !changed {
                break;
            }
        }
        Ok(Self {
            predecessors,
            dominators,
            entry,
        })
    }

    // A definition can need a phi where it dominates an incoming path
    // but does not strictly dominate the join. Include the header itself
    // for definitions reaching a loop back edge.
    fn candidates(&self, graph: &Graph<'_>) -> Vec<BTreeSet<Fact>> {
        let mut frontier = vec![BTreeSet::new(); graph.blocks.len()];
        for (join, preds) in self.predecessors.iter().enumerate() {
            if preds.len() < 2 {
                continue;
            }
            for &pred in preds {
                for &id in &self.dominators[pred] {
                    if id == join || !self.dominators[join].contains(&id) {
                        frontier[id].insert(join);
                    }
                }
            }
        }
        let mut pending = Vec::new();
        for (id, block) in graph.blocks.iter().enumerate() {
            let writes = block.operations.iter().filter_map(|op| op.access().1);
            for fact in self.entry[id].keys().copied().chain(writes) {
                pending.push((id, fact));
            }
        }
        let mut phis = vec![BTreeSet::new(); graph.blocks.len()];
        while let Some((id, fact)) = pending.pop() {
            for &join in &frontier[id] {
                if phis[join].insert(fact) {
                    pending.push((join, fact));
                }
            }
        }
        phis
    }
}

impl Ssa {
    fn build(graph: &Graph<'_>, body: &IntegerBody, parameters: usize) -> Result<Self> {
        let flow = Flow::new(graph, body, parameters)?;
        let candidates = flow.candidates(graph);
        let mut blocks: Vec<_> = graph.blocks.iter().map(|_| SsaBlock::default()).collect();
        let mut exits = vec![Names::new(); blocks.len()];
        let mut pending = Vec::new();

        // Strict dominators always precede their children in depth order,
        // even when a return join was allocated before its predecessors.
        let mut order: Vec<_> = (0..blocks.len()).collect();
        order.sort_by_key(|&id| flow.dominators[id].len());
        for id in order {
            let mut names = flow.dominators[id]
                .iter()
                .copied()
                .filter(|&d| d != id)
                .max_by_key(|&d| flow.dominators[d].len())
                .map(|parent| exits[parent].clone())
                .unwrap_or_default();
            for (&fact, &name) in &flow.entry[id] {
                // A new tested row invalidates the previous row's payload.
                if let Fact::Tag(slot) = fact {
                    names.remove(&Fact::Slot(slot));
                }
                names.insert(fact, name);
            }
            for &fact in &candidates[id] {
                names.insert(fact, Name::Phi(id, fact));
            }
            let block = &graph.blocks[id];
            let accesses = block
                .operations
                .iter()
                .map(|op| op.access())
                .chain([(block.end.reads(), None)]);
            for (position, (reads, write)) in accesses.enumerate() {
                let mut uses = Names::new();
                for fact in reads {
                    let &name = names.get(&fact).ok_or(Error::Undefined(fact.index()))?;
                    uses.insert(fact, name);
                    pending.push(name);
                }
                blocks[id].uses.push(uses);
                if let Some(fact) = write {
                    names.insert(fact, Name::Write(id, position));
                }
            }
            exits[id] = names;
        }

        // Materialize only phis reachable from real reads. Record each
        // one before processing the worklist again to break cycles.
        while let Some(name) = pending.pop() {
            let Name::Phi(id, fact) = name else { continue };
            if blocks[id].phis.contains_key(&fact) {
                continue;
            }
            let mut inputs = Inputs::new();
            for &pred in &flow.predecessors[id] {
                let &input = exits[pred]
                    .get(&fact)
                    .ok_or(Error::Undefined(fact.index()))?;
                inputs.insert(pred, input);
                pending.push(input);
            }
            blocks[id].phis.insert(fact, inputs);
        }
        // A return join may have a smaller block ID than its predecessors.
        // Only a jump back to a dominator closes a structured loop.
        let mut back_edges = BTreeSet::new();
        for (to, preds) in flow.predecessors.iter().enumerate() {
            for &from in preds {
                if flow.dominators[from].contains(&to) {
                    back_edges.insert((from, to));
                }
            }
        }
        let ssa = Self {
            blocks,
            parameters: flow.entry[0].clone(),
            back_edges,
        };
        ssa.verify(graph, &flow)?;
        Ok(ssa)
    }

    // Independently walk backwards to the first definition on every path.
    // Dominance alone would accept a stale pre-loop value after a write.
    fn check_use(
        &self,
        graph: &Graph<'_>,
        flow: &Flow,
        id: Id,
        before: usize,
        fact: Fact,
        name: Name,
    ) -> Result<()> {
        let mut pending = vec![(id, before)];
        let mut visited = BTreeSet::new();
        while let Some((block, end)) = pending.pop() {
            if !visited.insert((block, end)) {
                continue;
            }
            let operations = &graph.blocks[block].operations[..end];
            let reaching = if let Some(pos) = operations
                .iter()
                .rposition(|op| op.access().1 == Some(fact))
            {
                Name::Write(block, pos)
            } else if self.blocks[block].phis.contains_key(&fact) {
                Name::Phi(block, fact)
            } else if let Some(&entry) = flow.entry[block].get(&fact) {
                entry
            } else {
                if block == 0
                    || matches!(fact, Fact::Slot(i) if flow.entry[block].contains_key(&Fact::Tag(i)))
                {
                    return Err(Error::Undefined(fact.index()));
                }
                for &pred in &flow.predecessors[block] {
                    pending.push((pred, graph.blocks[pred].operations.len()));
                }
                continue;
            };
            if reaching != name {
                return Err(Error::InvalidUse(id));
            }
        }
        Ok(())
    }

    fn verify(&self, graph: &Graph<'_>, flow: &Flow) -> Result<()> {
        for (id, block) in graph.blocks.iter().enumerate() {
            let ssa = &self.blocks[id];
            let preds = &flow.predecessors[id];
            if matches!(block.end, End::Replay) && !ssa.phis.is_empty() {
                return Err(Error::InvalidInputs(id));
            }
            for (&fact, inputs) in &ssa.phis {
                if preds.len() < 2 || inputs.keys().ne(preds.iter()) {
                    return Err(Error::InvalidInputs(id));
                }
                for (&pred, &input) in inputs {
                    self.check_use(
                        graph,
                        flow,
                        pred,
                        graph.blocks[pred].operations.len(),
                        fact,
                        input,
                    )?;
                }
            }
            if ssa.uses.len() != block.operations.len() + 1 {
                return Err(Error::InvalidUse(id));
            }
            let reads = block
                .operations
                .iter()
                .map(|op| op.access().0)
                .chain([block.end.reads()]);
            for (pos, facts) in reads.enumerate() {
                let uses = &ssa.uses[pos];
                if uses
                    .keys()
                    .copied()
                    .ne(facts.into_iter().collect::<BTreeSet<_>>())
                {
                    return Err(Error::InvalidUse(id));
                }
                for (&fact, &name) in uses {
                    self.check_use(graph, flow, id, pos, fact, name)?;
                }
            }
        }
        Ok(())
    }
}
