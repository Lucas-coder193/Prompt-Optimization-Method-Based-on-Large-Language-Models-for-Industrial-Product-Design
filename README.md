# Prompt-Optimization-Method-Based-on-Large-Language-Models-for-Industrial-Product-Design
This project uses a ChatGPT plugin with Stable Diffusion to optimize prompts for industrial product design, generating accurate 2D images. It also supports 2D-to-3D conversion for visualization. Implemented in Python, it helps designers quickly produce AI-assisted designs.

## Features

### ChatGPT Integration
* ChatGPT is good at staying on track, but bad at being creative within a prompt. Use multiprompt `::` when you want to mix wildy different things.

### Multiprompt

You can split a prompt into multiple parts by using `::`.
This is useful if ChatGPT has a hard time returning a complex prompt.

> Example: `Make a prompt describing an old cabin in the woods:: Make a color description`        

You can also add a number behind to get a certain amount of results. This will result in a combination of all possible solutions.
The following example would give you 12 (4*3) images.

> Example: `Make a prompt describing an old cabin in the woods::4 Make a color description::3`    

## Examples

[![name](images/change_color.jpg)](images/change_color.jpg?raw=true)

[![name](images/make_prompt.jpg)](images/make_prompt.jpg?raw=true)

[![name](images/multiprompt.jpg)](images/multiprompt.jpg?raw=true)
