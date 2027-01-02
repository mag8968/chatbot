"""Skills page: switch skills on and off, edit them, and write new ones."""

import streamlit as st

from harness import skills, settings

NAME_HELP = "Lowercase letters, digits and hyphens, for example `meeting-notes`."
DESCRIPTION_HELP = "Tells the agent when to use this skill."


def toggle_skill(name: str) -> None:
    skills.set_enabled(name, st.session_state[f"skill_on:{name}"])


def save_skill(name: str) -> None:
    try:
        skills.save(name, st.session_state[f"skill_description:{name}"], st.session_state[f"skill_body:{name}"])
    except ValueError as err:
        st.session_state[f"skill_error:{name}"] = str(err)
    else:
        st.toast("Saved")


def create_skill() -> None:
    name = st.session_state["new_skill_name"].strip()
    try:
        if skills.exists(name):
            raise ValueError(f"There is already a skill called `{name}`. Choose another name.")
        skills.save(name, st.session_state["new_skill_description"], st.session_state["new_skill_body"])
    except ValueError as err:
        st.session_state["new_skill_error"] = str(err)
    else:
        for key in ("new_skill_name", "new_skill_description", "new_skill_body"):
            st.session_state[key] = ""
        st.toast("Skill created")


@st.dialog("Delete skill?")
def confirm_delete(name: str) -> None:
    st.write(f"The skill `{name}` and its instructions will be deleted. This can't be undone.")
    with st.container(horizontal=True, horizontal_alignment="right"):
        cancel = st.button("Cancel", key="skill_delete_cancel")
        delete = st.button("Delete skill", key="skill_delete_confirm", type="primary", icon=":material/delete:")
    if cancel:
        st.rerun()
    if delete:
        try:
            skills.delete(name)
        except ValueError as err:
            st.error(str(err))
        else:
            st.session_state["skill_flash"] = "Skill deleted"
            st.rerun()


st.caption(
    "Skills are reusable instructions the agent follows when a task matches. "
    "To use one yourself, start a chat message with `/` and its name."
)

if message := st.session_state.pop("skill_flash", None):
    st.toast(message)

found = skills.list_skills()
switched_off = set(settings.load()["disabled_skills"])

if not found:
    st.info("You have no skills yet. Create your first one below.", icon=":material/lightbulb:")

for skill in found:
    with st.container(border=True):
        with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center"):
            st.markdown(f"`{skill.name}`", width="content")
            st.toggle(
                "Enabled",
                value=skill.name not in switched_off,
                key=f"skill_on:{skill.name}",
                on_change=toggle_skill,
                args=(skill.name,),
            )
        st.text(skill.description or "No description yet.")
        with st.expander(f"Edit {skill.name}", key=f"skill_edit:{skill.name}", icon=":material/edit:"):
            st.text_input(
                "Description", value=skill.description, key=f"skill_description:{skill.name}", help=DESCRIPTION_HELP
            )
            st.text_area("Instructions", value=skill.body, key=f"skill_body:{skill.name}", height=300)
            if error := st.session_state.pop(f"skill_error:{skill.name}", None):
                st.error(error)
            with st.container(horizontal=True, horizontal_alignment="distribute"):
                st.button(
                    "Save",
                    key=f"skill_save:{skill.name}",
                    type="primary",
                    icon=":material/save:",
                    on_click=save_skill,
                    args=(skill.name,),
                )
                st.button(
                    "Delete",
                    key=f"skill_delete:{skill.name}",
                    icon=":material/delete:",
                    on_click=confirm_delete,
                    args=(skill.name,),
                )

st.subheader("New skill")
with st.container(border=True):
    st.text_input("Name", key="new_skill_name", help=NAME_HELP)
    st.text_input("Description", key="new_skill_description", help=DESCRIPTION_HELP)
    st.text_area("Instructions", key="new_skill_body", height=250)
    if error := st.session_state.pop("new_skill_error", None):
        st.error(error)
    st.button("Create", key="new_skill_create", type="primary", icon=":material/add:", on_click=create_skill)
