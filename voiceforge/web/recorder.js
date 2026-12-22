// Runs in the audio thread and hands every block of the microphone to the page.
registerProcessor(
  "recorder",
  class extends AudioWorkletProcessor {
    process([input]) {
      if (input[0]?.length) this.port.postMessage(input[0].slice());
      return true;
    }
  }
);
