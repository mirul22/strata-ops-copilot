import pytest

from eval.run import main


def test_trial_embedding_cannot_be_used_for_llm_answers(
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Its threshold is not set yet, so a paid run on it would be wasted.
    with pytest.raises(SystemExit):
        main(["--label", "x", "--answer", "llm", "--embedding", "multilingual"])
    assert "extract" in capsys.readouterr().err
