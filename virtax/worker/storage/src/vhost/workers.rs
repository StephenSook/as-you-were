use std::sync::mpsc::{Receiver, Sender, channel};
use std::sync::{Arc, Mutex, PoisonError};
use std::thread::JoinHandle;

type Work = Box<dyn FnOnce() + Send>;

pub struct Workers {
    send: Option<Sender<Work>>,
    threads: Vec<JoinHandle<()>>,
}

impl Workers {
    pub fn new(count: usize) -> std::io::Result<Self> {
        let (send, receive) = channel::<Work>();
        let receive = Arc::new(Mutex::new(receive));
        let threads = (0..count)
            .map(|_| {
                let receive = receive.clone();
                std::thread::Builder::new()
                    .name("virtax-blk-io".into())
                    .spawn(move || work(&receive))
            })
            .collect::<std::io::Result<_>>()?;
        Ok(Self {
            send: Some(send),
            threads,
        })
    }

    pub fn run(&self, work: impl FnOnce() + Send + 'static) {
        if let Some(send) = &self.send
            && let Err(refused) = send.send(Box::new(work))
        {
            (refused.0)();
        }
    }
}

fn work(receive: &Mutex<Receiver<Work>>) {
    loop {
        let next = receive
            .lock()
            .unwrap_or_else(PoisonError::into_inner)
            .recv();
        match next {
            Ok(work) => work(),
            Err(_) => return,
        }
    }
}

impl Drop for Workers {
    fn drop(&mut self) {
        self.send = None;
        // The last to hold it can be a request that ends after its ring: then
        // this is one of these threads, and it ends as it returns.
        let own = std::thread::current().id();
        for thread in self.threads.drain(..) {
            if thread.thread().id() != own {
                let _ = thread.join();
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_threads_end_when_one_of_them_is_the_last_to_let_go() {
        let workers = Arc::new(Workers::new(4).unwrap());
        let (alone, is_alone) = channel::<()>();
        let (ended, has_ended) = channel();
        let last = workers.clone();
        workers.run(move || {
            is_alone.recv().unwrap();
            drop(last);
            ended.send(()).unwrap();
        });
        drop(workers);
        alone.send(()).unwrap();
        has_ended.recv().expect("it goes on after that");
    }
}
