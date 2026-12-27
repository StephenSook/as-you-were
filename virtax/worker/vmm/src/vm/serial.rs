use std::io;

use tokio::sync::mpsc::UnboundedSender;
use vm_superio::serial::{NoEvents, SerialState};
use vm_superio::{Serial, Trigger};
use vmm_sys_util::eventfd::EventFd;

use super::bus::Device;
use crate::keep::access::Answers;
use crate::proto::{kept, saved};

pub struct Raise(pub EventFd);

impl Trigger for Raise {
    type E = io::Error;

    fn trigger(&self) -> io::Result<()> {
        self.0.write(1)
    }
}

pub struct Out {
    to: UnboundedSender<Vec<u8>>,
    /// What the machine wrote and is not handed on yet, of a port that is
    /// kept: it is written down first that the machine wrote it, so that no
    /// byte is handed on twice.
    held: Option<Vec<u8>>,
}

impl Out {
    fn new(to: UnboundedSender<Vec<u8>>) -> Self {
        Self { to, held: None }
    }

    fn hand_on(&mut self) {
        if let Some(held) = self.held.as_mut().filter(|held| !held.is_empty()) {
            let _ = self.to.send(std::mem::take(held));
        }
    }
}

impl io::Write for Out {
    fn write(&mut self, bytes: &[u8]) -> io::Result<usize> {
        match &mut self.held {
            Some(held) => held.extend_from_slice(bytes),
            None => {
                let _ = self.to.send(bytes.to_vec());
            }
        }
        Ok(bytes.len())
    }

    fn flush(&mut self) -> io::Result<()> {
        Ok(())
    }
}

pub struct Port(Serial<Raise, NoEvents, Out>, Option<Answers>);

const DATA: u64 = 0;

impl Port {
    pub fn new(interrupt: EventFd, out: UnboundedSender<Vec<u8>>) -> Self {
        Self(Serial::new(Raise(interrupt), Out::new(out)), None)
    }

    /// Writes the port to `answers`, and each change of it from now on
    /// before the machine sees it.
    pub fn keep(&mut self, answers: Answers) {
        self.0.writer_mut().held = Some(Vec::new());
        self.1 = Some(answers);
        self.changed(None);
    }

    fn state(&self) -> kept::SerialPort {
        kept::SerialPort {
            serial: Some(self.save()),
            answered: Vec::new(),
        }
    }

    fn changed(&mut self, given: Option<&[u8]>) {
        if self.1.is_none() {
            return;
        }
        let state = self.state();
        if let Some(answers) = &mut self.1 {
            answers.changed(&state, given);
        }
    }

    pub fn restore(
        saved: &saved::Serial,
        interrupt: EventFd,
        out: UnboundedSender<Vec<u8>>,
    ) -> anyhow::Result<Self> {
        let byte = |value: u32| u8::try_from(value);
        let state = SerialState {
            baud_divisor_low: byte(saved.baud_divisor_low)?,
            baud_divisor_high: byte(saved.baud_divisor_high)?,
            interrupt_enable: byte(saved.interrupt_enable)?,
            interrupt_identification: byte(saved.interrupt_identification)?,
            line_control: byte(saved.line_control)?,
            line_status: byte(saved.line_status)?,
            modem_control: byte(saved.modem_control)?,
            modem_status: byte(saved.modem_status)?,
            scratch: byte(saved.scratch)?,
            in_buffer: saved.in_buffer.clone(),
        };
        let serial = Serial::from_state(&state, Raise(interrupt), NoEvents, Out::new(out))
            .map_err(|error| anyhow::anyhow!("the serial port cannot be restored: {error:?}"))?;
        Ok(Self(serial, None))
    }

    pub fn save(&self) -> saved::Serial {
        let state = self.0.state();
        saved::Serial {
            baud_divisor_low: u32::from(state.baud_divisor_low),
            baud_divisor_high: u32::from(state.baud_divisor_high),
            interrupt_enable: u32::from(state.interrupt_enable),
            interrupt_identification: u32::from(state.interrupt_identification),
            line_control: u32::from(state.line_control),
            line_status: u32::from(state.line_status),
            modem_control: u32::from(state.modem_control),
            modem_status: u32::from(state.modem_status),
            scratch: u32::from(state.scratch),
            in_buffer: state.in_buffer,
        }
    }

    pub fn type_in(&mut self, bytes: &[u8]) -> usize {
        let taken = match self.0.enqueue_raw_bytes(bytes) {
            Ok(taken) => taken,
            Err(error) => {
                tracing::debug!(?error, "the serial port takes no more for now");
                0
            }
        };
        self.changed(None);
        taken
    }
}

impl Device for Port {
    fn read(&mut self, offset: u64, data: &mut [u8]) {
        if let (Some(byte), Ok(offset)) = (data.first_mut(), u8::try_from(offset)) {
            *byte = self.0.read(offset);
        }
        self.changed(Some(data));
    }

    fn write(&mut self, offset: u64, data: &[u8]) {
        if let (Some(byte), Ok(offset)) = (data.first(), u8::try_from(offset))
            && let Err(error) = self.0.write(offset, *byte)
        {
            tracing::debug!(?error, "the serial port refused a write");
        }
        if self.1.is_none() {
            return;
        }
        // What is written to the data register goes out and changes nothing
        // of the port: that it went out is written down all the same.
        let state = self.state();
        if let Some(answers) = &mut self.1 {
            match offset {
                DATA => answers.always(&state, None),
                _ => answers.changed(&state, None),
            }
        }
        self.0.writer_mut().hand_on();
    }
}
