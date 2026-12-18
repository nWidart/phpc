use super::Response;
use std::time::Duration;

/// An opt-in dispatch budget for a stream of comparable requests. Keep one
/// estimator per workload and feed it only completed responses. Pass
/// scheduled_time + budget() to try_schedule_until or try_submit_until.
pub struct AdaptiveDeadline {
    target: Duration,
    budget: Duration,
    samples: [Duration; 128],
    next: usize,
    count: usize,
}

impl AdaptiveDeadline {
    /// Initially split the target evenly between admission and execution.
    pub fn new(target: Duration) -> Self {
        Self {
            target,
            budget: target / 2,
            samples: [Duration::ZERO; 128],
            next: 0,
            count: 0,
        }
    }

    pub fn budget(&self) -> Duration {
        self.budget
    }

    /// Reserve recent p95 service time plus 10% for variation. Queueing
    /// reflects prior admission decisions, so it must not feed back into
    /// the service estimate. Bound the reserve to 20–75% of the target
    /// so that a stall cannot shut off all future observations.
    pub fn observe(&mut self, response: &Response) {
        let service = response.elapsed.saturating_sub(response.queued);
        self.samples[self.next] = service.min(self.target);
        self.next = (self.next + 1) % self.samples.len();
        self.count = (self.count + 1).min(self.samples.len());
        if self.count >= 32 && self.next.is_multiple_of(16) {
            let mut recent = self.samples;
            let rank = (95 * self.count).div_ceil(100) - 1;
            let p95 = *recent[..self.count].select_nth_unstable(rank).1;
            let reserve = p95
                .saturating_add(p95 / 10)
                .clamp(self.target / 5, self.target - self.target / 4);
            self.budget = self.target - reserve;
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn feed(policy: &mut AdaptiveDeadline, count: usize, service: u64, queue: u64) {
        for _ in 0..count {
            policy.observe(&Response {
                status: 200,
                headers: vec![],
                body: vec![],
                queued: Duration::from_micros(queue),
                elapsed: Duration::from_micros(service + queue),
            });
        }
    }

    #[test]
    fn ignores_queue_and_adapts_in_both_directions() {
        let mut policy = AdaptiveDeadline::new(Duration::from_millis(2));
        feed(&mut policy, 31, 500, 3000);
        assert_eq!(policy.budget().as_micros(), 1000);
        feed(&mut policy, 1, 500, 0);
        assert_eq!(policy.budget().as_micros(), 1450);
        feed(&mut policy, 128, 1000, 0);
        assert_eq!(policy.budget().as_micros(), 900);
        feed(&mut policy, 128, 500, 1500);
        assert_eq!(policy.budget().as_micros(), 1450);
    }

    #[test]
    fn nearest_rank_and_limits_protect_against_outliers_and_starvation() {
        let mut policy = AdaptiveDeadline::new(Duration::from_millis(2));
        feed(&mut policy, 122, 1, 0);
        feed(&mut policy, 6, 20_000, 0);
        assert_eq!(policy.budget().as_micros(), 1600);
        feed(&mut policy, 1, 20_000, 0);
        feed(&mut policy, 15, 1, 0);
        assert_eq!(policy.budget().as_micros(), 500);
        feed(&mut policy, 128, 1, 0);
        assert_eq!(policy.budget().as_micros(), 1600);
    }
}
