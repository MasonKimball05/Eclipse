from browser.page_chat import prompt_for, transcript


def test_the_prompt_carries_the_page_and_the_conversation_so_far():
    prompt = prompt_for("Rust 1.80", "https://blog.rust-lang.org/x", "The release adds LazyCell.",
                        [["What's new?", "LazyCell."], ["Unanswered", ""]], "Is it stable?")
    assert "<page>" in prompt and "The release adds LazyCell." in prompt
    assert "Question: What's new?\nAnswer: LazyCell." in prompt and "Unanswered" not in prompt
    assert prompt.rstrip().endswith("Question: Is it stable?")
    many = [[f"q{i}", f"a{i}"] for i in range(10)]
    assert "q0" not in prompt_for("t", "u", "x", many, "next") and "q9" in prompt_for("t", "u", "x", many, "next")


def test_the_transcript_shows_each_question_and_its_answer():
    text = transcript([["Summarize", "- one\n- two"], ["Who wrote it?", ""]])
    assert text.startswith("**Summarize**\n\n- one") and "**Who wrote it?**\n\n*Reading the page…*" in text
    assert transcript([]) == ""


def test_a_new_conversation_on_one_tab_leaves_anothers_question_alone():
    """One question at a time, for whichever tab asked: New Conversation on tab B cancelled tab A's (its question
    gone, or a half answer left as if it were all of it, and sent as such with the next question)."""
    from types import SimpleNamespace
    from browser.page_chat import PageChat
    a, b = SimpleNamespace(id="a"), SimpleNamespace(id="b")
    cancelled = []
    chat = SimpleNamespace(tab=b, _asking_tab=a, chats={"a": [["What's this?", "It's a"]], "b": [["Hi", "Hello"]]},
                           request=SimpleNamespace(cancel=lambda: cancelled.append(1)), refresh=lambda: None,
                           input=SimpleNamespace(setFocus=lambda: None))
    chat.cancel = lambda: PageChat.cancel(chat)
    PageChat.clear(chat)
    assert cancelled == [] and chat.chats["a"] == [["What's this?", "It's a"]] and "b" not in chat.chats
    chat.tab = a
    PageChat.cancel(chat)  # (asked something else on A: the half answer says it stopped)
    assert cancelled == [1] and chat.chats["a"][0][1].endswith("*(Stopped)*")
