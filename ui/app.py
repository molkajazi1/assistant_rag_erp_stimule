"""Streamlit chat front end for the ERP RAG assistant.

Layout only: the HTTP call and history-building live in `chat_client.py`. Run it with
`docker compose up api ui`, then open http://localhost:8501.
"""

import streamlit as st
from chat_client import ApiError, api_url, ask, assistant_message

st.set_page_config(page_title="ERP RAG assistant", page_icon=":material/receipt_long:")
st.title("ERP RAG assistant")
st.caption("Questions over a synthetic ERP corpus: invoices, stock, orders.")

if "messages" not in st.session_state:
    st.session_state.messages = []

with st.sidebar:
    st.write(f"API: `{api_url()}`")
    if st.button("New conversation"):
        st.session_state.messages = []
        st.rerun()


def show(message: dict) -> None:
    with st.chat_message(message["role"]):
        if message.get("needs_clarification"):
            st.info("Clarifying question: reply below to answer it.", icon=":material/help:")
        st.markdown(message["content"])
        if message.get("source_ids"):
            st.caption("Sources: " + ", ".join(f"`{s}`" for s in message["source_ids"]))


for message in st.session_state.messages:
    show(message)

if question := st.chat_input("Ask about invoices, stock or orders"):
    user_message = {"role": "user", "content": question}
    show(user_message)
    try:
        with st.spinner("Thinking..."):
            answer = ask(question, st.session_state.messages)
    except ApiError as error:
        st.error(str(error))
    else:
        reply = assistant_message(answer)
        st.session_state.messages += [user_message, reply]
        show(reply)
