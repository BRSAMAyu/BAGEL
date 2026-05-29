"""Shared TUI stylesheet for all BAGEL-Coder screens."""

SCREEN_CSS = """
#chat_layout {
    height: 1fr;
}
#left_column {
    width: 55%;
    height: 1fr;
    border-right: solid #ff9800;
    padding: 1 2;
}
#right_column {
    width: 45%;
    height: 1fr;
    padding: 1 2;
}
#left_pane_title {
    text-align: center;
    margin-bottom: 1;
}
#chat_input {
    dock: bottom;
    margin-top: 1;
    border: tall #ff9800;
}
#status_bar {
    height: 3;
}
#session_container {
    padding: 2 4;
    background: #1e1e1e;
    border: solid #ff9800;
    width: 70;
    height: 35;
    align: center middle;
}
#session_title {
    text-align: center;
    margin-bottom: 2;
}
#session_list {
    height: 20;
    border: tall #757575;
    margin-bottom: 2;
}
#cancel_btn {
    align: center middle;
}
#help_container {
    padding: 2 4;
    background: #1e1e1e;
    border: solid #ff9800;
    width: 60;
    height: 30;
    align: center middle;
}
#title {
    text-align: center;
    margin-bottom: 2;
}
#content {
    margin-bottom: 2;
}
#close_btn {
    align: center middle;
}
"""
