// Simple Sound Manager for the shop
const SoundManager = {
    audioContext: null,
    sounds: {
        click: 'https://actions.google.com/sounds/v1/ui/button_toggle.ogg',
        success: 'https://actions.google.com/sounds/v1/ui/positive_generate_tone.ogg'
    },
    async play(type) {
        try {
            if (!this.audioContext) this.audioContext = new (window.AudioContext || window.webkitAudioContext)();
            const response = await fetch(this.sounds[type]);
            const arrayBuffer = await response.arrayBuffer();
            const audioBuffer = await this.audioContext.decodeAudioData(arrayBuffer);
            const source = this.audioContext.createBufferSource();
            source.buffer = audioBuffer;
            source.connect(this.audioContext.destination);
            source.start(0);
        } catch (e) {
            console.log('Audio playback prevented or failed:', e);
        }
    }
};

// Hook into buttons
document.addEventListener("click", (e) => {
    const btn = e.target.closest(".btn, .pill, .wish-float");
    if (btn) {
        SoundManager.play("click");
    }
});
