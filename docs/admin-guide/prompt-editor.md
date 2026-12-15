# Prompt Editor

Open **Tools** > **Prompt Viewer** to inspect the instructions used for an extraction. Administrators see **Prompt Editor** and can revise stored templates. [Open the Roles prompt](/tools/prompts/1/roles?pass=facts&case=latest)

![Public Prompt Viewer showing the Roles template, the selected Facts pass and its template variables](../assets/images/screenshots/prompt-editor-template.png)

## Inspect the prompt for a case

1. Select the component and pass in the left column. Choose an opinion under **Test Case**. Facts and Discussion can supply different evidence for the same component.
2. Open **Template** to read the system and user instructions. **Template Variables** identifies the inputs. For example, the Roles template can draw existing class definitions from `{{ existing_roles_text }}` and evidence from `{{ case_text }}`.
3. Open **Preview** to see the saved template with its variables resolved. The preview combines the selected case text with the relevant ontology definitions. With no case selected, it can still show the ontology inputs and placeholders for case data.
4. Use **History** to check version numbers, dates and change descriptions. For Step 4 prompts assembled in Python, the phase viewer identifies the source used to build the prompt. Stored templates have their own version histories.

## Change and test a stored template

As an administrator, edit the instructions in **Template** and choose **Save**. Saving creates a version. Reopen **Preview** to check the saved change against a specific case and pass.

Choose **Test** > **Run Test Extraction** when you want a model response. This sends the rendered prompt to the configured model and displays the response, parsed entities and elapsed time. Test results stay in the editor. A case pipeline run is required to stage entities for review and commit. [Running Extractions](../analysis/running-extractions.md)

To restore the user template and its variable schema, open **History** and choose **Revert** for the earlier version. Edit the system prompt separately if it also needs to change. [LLM Request Flow](architecture.md#llm-request-flow)
