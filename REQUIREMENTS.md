# Reply Helper requirements

Source of truth for the app. Status: server side of section 1 built (screenshot reading, per-contact memory). Android button and screen recording upload built, not yet tried on a phone or with a real AI.

## 1. Screen reader and conversation memory

1. One button takes a screenshot of the current screen and sends it to the AI.
2. The AI reads the received message and writes a reply.
3. The reply has a Copy button. When the next message arrives, press the button again for a new reply.
4. The app recognizes the contact's name from the screenshot.
5. Each contact has their own memory. The app switches to it automatically, or creates it if new.
6. It reads back through the conversation so it stays current.
7. Memory never crosses between conversations.

## Platform limits to design around

- A web page on a phone cannot screenshot other apps. A phone shortcut or native app is needed for the button.
- A screenshot only shows what is on screen. Older messages have to be captured by scrolling up and screenshotting.
- Telling who said what, and reading names reliably, needs an AI model that accepts images.

## Phone: Android

- Screen recording (scrolling up through a chat) is wanted as another way to feed the AI. The name must still be recognized.

## Open questions

- None. Chosen: floating button (Android app).
