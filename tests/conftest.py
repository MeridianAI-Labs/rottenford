import pytest

from hundredfold.store import Sample


@pytest.fixture
def make():
    """Samples from a list of texts, or of (text, stop reason) pairs."""

    def build(texts, prompt="p", model="m", **more):
        out = []
        for i, t in enumerate(texts):
            text, stop = t if isinstance(t, tuple) else (t, "stop")
            out.append(Sample(prompt, model, i, text=text, stop_reason=stop, **more))
        return out

    return build
