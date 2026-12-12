class FakeSTT:
    def __init__(self, text: str = "I have five years of experience building ML systems.") -> None:
        self.text = text
        self.calls = 0

    def transcribe(self, audio: bytes, mime_type: str) -> str:
        self.calls += 1
        return self.text
