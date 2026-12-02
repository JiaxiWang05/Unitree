# Fault report: G1 built-in speaker silent (draft for Unitree / the dealer)

Ready to paste into an email. Fill in the bracketed fields from the Unitree app
(Setting → About Robot) and attach the screenshots and a short video of the speaker test.

---

**Subject:** G1 EDU [serial number] — built-in speaker produces no sound (LED and voice service respond)

Hello,

Our Unitree G1 EDU (robot name G1_06864, serial number [SN], firmware [version from About Robot])
produces no sound from its built-in speaker. We have ruled out settings and our own software:

1. **SDK calls succeed but nothing is heard.** Through `unitree_sdk2_python` `AudioClient` on PC2:
   `SetVolume(70)` returns 0 and `GetVolume` then reports 70; `LedControl` returns 0 and the head
   light changes colour as commanded; `TtsMaker("Hello, this is the speaker test.", 0)` returns 0;
   `PlayStream` with 16 kHz mono 16-bit audio returns 0 for every chunk. **No sound** from either
   the robot's own text-to-speech or our audio.
2. **App settings are correct.** Voice Interaction Mode: Wake-up Conversation Mode; Voice Volume
   100%; Offline Voice Playback on. Service Status: every service Functional, including
   `audio_player_service`, `vui_service 2.1.0.47` and `chat_go 1.9.4.75`.
3. **Power cycle does not help.** Same result after a full shutdown and restart (2 Dec 2026).
4. **Built-in microphone also silent.** The microphone multicast (239.168.123.161:5555) delivers
   packets, but every sample is zero (-120 dBFS), in wake-up mode, with chat_go on and off. The
   robot does not respond to its wake word.
5. Body Info → Error Flag shows Normal for all joints; we could not find an audio health page.
6. [Optional, from the next session: with the volume at 100%, is there any hiss at the speaker?]

Since the LED (driven by the same voice service) works but neither the speaker nor the microphone
does, we suspect the head audio board, the amplifier or its wiring. Could you advise how to check
this, or arrange a repair? Has this unit's speaker worked before delivery?

Attachments: About Robot screenshot (firmware, SN), Audio settings, Service Status, a short video
of the speaker test (head light changing colour, no sound).

Kind regards,
[name], Durham University

---

中文摘要：机器人自带喇叭不出声。SDK 的 SetVolume / LedControl / TtsMaker / PlayStream 都返回 0，
头灯能按指令变色，但机器人自己的 TTS 和我们的音频都没有声音；app 里唤醒模式、音量 100%、离线语音播放都已打开，
所有服务都正常；完整重启后一样；自带麦克风也只传全零数据。怀疑头部音频板、功放或线路故障。
附件：About Robot 截图（固件、SN）、音频设置、服务状态、喇叭测试视频。
