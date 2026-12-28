// Robust Web Audio API Synthesizer with automatic AudioContext activation on first touch/click
const SoundManager = {
    audioCtx: null,

    init() {
        if (!this.audioCtx) {
            const AudioContext = window.AudioContext || window.webkitAudioContext;
            this.audioCtx = new AudioContext();
        }
        if (this.audioCtx.state === 'suspended') {
            this.audioCtx.resume();
        }
    },

    playPop() {
        try {
            this.init();
            if (!this.audioCtx) return;
            const now = this.audioCtx.currentTime;
            const osc = this.audioCtx.createOscillator();
            const gain = this.audioCtx.createGain();

            osc.type = 'sine';
            osc.frequency.setValueAtTime(440, now);
            osc.frequency.exponentialRampToValueAtTime(880, now + 0.1);

            gain.gain.setValueAtTime(0.2, now);
            gain.gain.exponentialRampToValueAtTime(0.001, now + 0.1);

            osc.connect(gain);
            gain.connect(this.audioCtx.destination);

            osc.start(now);
            osc.stop(now + 0.1);
        } catch (e) {
            console.log("Audio play error:", e);
        }
    },

    playSuccess() {
        try {
            this.init();
            if (!this.audioCtx) return;
            const now = this.audioCtx.currentTime;
            const osc = this.audioCtx.createOscillator();
            const gain = this.audioCtx.createGain();

            osc.type = 'triangle';
            osc.frequency.setValueAtTime(523.25, now); // C5
            osc.frequency.setValueAtTime(659.25, now + 0.1); // E5
            osc.frequency.setValueAtTime(783.99, now + 0.2); // G5

            gain.gain.setValueAtTime(0.2, now);
            gain.gain.exponentialRampToValueAtTime(0.001, now + 0.35);

            osc.connect(gain);
            gain.connect(this.audioCtx.destination);

            osc.start(now);
            osc.stop(now + 0.35);
        } catch (e) {
            console.log("Audio play error:", e);
        }
    }
};

// Unlock AudioContext on very first interaction anywhere on the document
['click', 'touchstart', 'keydown'].forEach(evt => {
    document.addEventListener(evt, () => {
        SoundManager.init();
    }, { once: true });
});

// Hook into buttons and interactive elements
document.addEventListener("click", (e) => {
    const target = e.target.closest(".btn, .pill, .wish-float, .thumb-btn, .icon-btn");
    if (!target) return;

    if (target.getAttribute("data-action") === "add-to-cart") {
        SoundManager.playTruck();
    } else if (target.getAttribute("type") === "submit") {
        SoundManager.playSuccess();
    } else {
        SoundManager.playPop();
    }
});

// Play a truck engine / honk sound effect on Add to Bag
SoundManager.playTruck = function() {
    try {
        this.init();
        const now = this.audioCtx.currentTime;
        const osc = this.audioCtx.createOscillator();
        const gain = this.audioCtx.createGain();

        // Simulate a short truck engine rumble or horn
        osc.type = 'sawtooth';
        osc.frequency.setValueAtTime(60, now); 
        osc.frequency.linearRampToValueAtTime(120, now + 0.3);

        gain.gain.setValueAtTime(0.1, now);
        gain.gain.exponentialRampToValueAtTime(0.01, now + 0.5);

        osc.connect(gain);
        gain.connect(this.audioCtx.destination);

        osc.start(now);
        osc.stop(now + 0.5);
    } catch (e) {
        console.log("Truck audio error:", e);
    }
};
