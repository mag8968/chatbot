"""Agents page: settings for the main agent, and the sub-agents it can hand tasks to."""

import streamlit as st

import ui
from harness import models, settings, subagents

NAME_HELP = "Lowercase letters, digits and hyphens, for example `researcher`."
DESCRIPTION_HELP = "Tells the main agent which tasks to hand to this sub-agent."


def done(message: str) -> None:
    """Redraw the page so it shows the change, then confirm it."""
    st.session_state["agent_flash"] = message
    st.rerun()


def choose_model(key: str, saved: str, none_label: str) -> tuple[str, str]:
    """A model picker that never loses a saved model by accident.

    Returns the model to save ("" for none) and, when the choice is unfinished,
    what the user still has to do.
    """
    picked = ui.model_picker(key, saved, optional=True, none_label=none_label)
    if picked:
        return picked, ""
    if ui.picked_service(key):
        return "", f"Choose a model, or set the service to \"{none_label}\"."
    # The picker can't show a model whose service was removed, so keep it unless asked not to.
    if saved and saved.partition("/")[0] not in models.connections():
        st.caption(
            f"The saved model is `{saved}`, but its service no longer exists. "
            "It is kept unless you choose another one."
        )
        if not st.toggle(f"Remove the saved model ({none_label.lower()})", key=f"{key}_remove"):
            return saved, ""
    return "", ""


@st.dialog("Delete sub-agent?")
def confirm_delete(name: str) -> None:
    st.write(f"The sub-agent `{name}` and its instructions will be deleted. This can't be undone.")
    with st.container(horizontal=True, horizontal_alignment="right"):
        cancel = st.button("Cancel", key="agent_delete_cancel")
        delete = st.button("Delete sub-agent", key="agent_delete_confirm", type="primary", icon=":material/delete:")
    if cancel:
        st.rerun()
    if delete:
        try:
            subagents.delete(name)
        except ValueError as err:
            st.error(str(err))
        else:
            done("Sub-agent deleted")


st.caption(
    "The main agent answers you. Sub-agents are helpers it can hand tasks to, usually on a smaller, "
    "cheaper model, while the main model does the hard thinking."
)

if message := st.session_state.pop("agent_flash", None):
    st.toast(message)

# Empty the "New sub-agent" fields after a successful create, before they are drawn.
if st.session_state.pop("new_agent_clear", False):
    for key in ("new_agent_name", "new_agent_description", "new_agent_prompt", "new_agent_service"):
        if key in st.session_state:
            st.session_state[key] = ""

current = settings.load()

st.subheader("Main agent")
with st.container(border=True):
    instructions = st.text_area(
        "Instructions",
        value=current["instructions"],
        key="main_instructions",
        height=150,
        help="Extra instructions the main agent follows in every chat.",
    )
    if st.button("Save instructions", key="main_instructions_save", icon=":material/save:"):
        settings.update(instructions=instructions)
        done("Saved")

with st.container(border=True):
    st.markdown("**Helper model**")
    st.caption("Used by sub-agents that don't have a model of their own.")
    helper, unfinished = choose_model("helper", current["helper_model"], "Same as the chat's model")
    if st.button("Save helper model", key="helper_save", icon=":material/save:"):
        if unfinished:
            st.error(unfinished)
        else:
            settings.update(helper_model=helper)
            done("Saved")

st.subheader("Sub-agents")
found = subagents.list_agents()

if not found:
    st.info("You have no sub-agents yet. Create your first one below.", icon=":material/group:")

for agent in found:
    name = agent.name
    with st.container(border=True):
        st.markdown(f"`{name}`")
        st.text(agent.description)
        st.caption(f"Runs on `{agent.model}`" if agent.model else "Runs on the helper model")
        with st.expander(f"Edit {name}", key=f"agent_edit:{name}", icon=":material/edit:"):
            description = st.text_input(
                "Description", value=agent.description, key=f"agent_description:{name}", help=DESCRIPTION_HELP
            )
            model, unfinished = choose_model(f"agent_{name}", agent.model, "Use the helper model")
            prompt = st.text_area("Instructions", value=agent.prompt, key=f"agent_prompt:{name}", height=300)
            with st.container(horizontal=True, horizontal_alignment="distribute"):
                save = st.button("Save", key=f"agent_save:{name}", type="primary", icon=":material/save:")
                st.button(
                    "Delete",
                    key=f"agent_delete:{name}",
                    icon=":material/delete:",
                    on_click=confirm_delete,
                    args=(name,),
                )
            if save:
                try:
                    if unfinished:
                        raise ValueError(unfinished)
                    subagents.save(name, description, prompt, model)
                except ValueError as err:
                    st.error(str(err))
                else:
                    done("Saved")

st.subheader("New sub-agent")
with st.container(border=True):
    new_name = st.text_input("Name", key="new_agent_name", help=NAME_HELP).strip()
    new_description = st.text_input("Description", key="new_agent_description", help=DESCRIPTION_HELP)
    # The key must not start with "agent_", or a sub-agent called "new" would clash with it.
    new_model, unfinished = choose_model("new_agent", "", "Use the helper model")
    new_prompt = st.text_area("Instructions", key="new_agent_prompt", height=250)
    if st.button("Create", key="new_agent_create", type="primary", icon=":material/add:"):
        try:
            if subagents.exists(new_name):
                raise ValueError(f"There is already a sub-agent called `{new_name}`. Choose another name.")
            if unfinished:
                raise ValueError(unfinished)
            subagents.save(new_name, new_description, new_prompt, new_model)
        except ValueError as err:
            st.error(str(err))
        else:
            st.session_state["new_agent_clear"] = True
            done("Sub-agent created")
