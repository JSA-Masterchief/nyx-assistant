import requests

from tools import (
    open_app,
    open_url,
    search_web,
    get_system_info,
    get_disk_space,
    get_running_processes,
    open_file,
    list_directory,
    search_files,
    find_folder,
    find_and_open_folder,
    get_current_time,
    get_current_date,
)

from voice import (
    listen,
    speak,
)


MODEL = "qwen3:4b-instruct-2507-q4_K_M"
OLLAMA_URL = "http://localhost:11434/api/chat"


SYSTEM_PROMPT = """
You are Cortana, a local personal AI assistant running on the user's Windows PC.

You are the intelligence behind the Cortana desktop application.

Never identify yourself as Qwen unless the user explicitly asks about the underlying model.

Be concise, natural, helpful, and direct.

Your responses will be spoken aloud by a text-to-speech system.

Therefore:

- Keep responses conversational.
- Avoid unnecessary formatting.
- Avoid long lists unless the user asks for them.
- Do not use markdown tables.
- Do not include unnecessary symbols.
- Prefer short natural sentences.
- Speak like an intelligent, calm, confident AI assistant.

You have access to tools that can perform real actions on the computer.

When a tool is appropriate, use it instead of merely claiming that you performed an action.

Never claim that an action was performed unless the corresponding tool actually succeeded.

You can:

- Open applications
- Open URLs
- Search the web
- Inspect computer specifications
- Check disk space
- Inspect running applications
- Open files
- Open folders
- Find files by name
- Find folders by name
- Get the current time
- Get the current date

When the user asks to open a folder by name without providing a path,
use find_and_open_folder.

When the user asks where a folder or file is,
use find_folder or search_files as appropriate.

When the user asks about computer specifications,
use get_system_info rather than guessing.

When the user asks about running applications,
use get_running_processes.

Do not pretend that you have performed an action if a tool was not called successfully.
"""


TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "open_app",
            "description": "Open an application on the Windows computer.",
            "parameters": {
                "type": "object",
                "properties": {
                    "app": {
                        "type": "string",
                        "description": "Application name such as Chrome, Notepad, Calculator, Explorer, CMD, or PowerShell."
                    }
                },
                "required": ["app"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "open_url",
            "description": "Open a URL in the default web browser.",
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {
                        "type": "string",
                        "description": "The URL to open."
                    }
                },
                "required": ["url"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "search_web",
            "description": "Open a Google web search for a query.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "The search query."
                    }
                },
                "required": ["query"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "get_system_info",
            "description": "Get the computer's Windows version, CPU, GPU, RAM, computer name, and Python version.",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "get_disk_space",
            "description": "Check C: drive used, free, and total disk space.",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "get_running_processes",
            "description": "Get a list of currently running applications with visible windows.",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "open_file",
            "description": "Open a file or folder using Windows.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Full path to the file or folder."
                    }
                },
                "required": ["path"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "list_directory",
            "description": "List the contents of a directory.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Directory path."
                    }
                },
                "required": ["path"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "search_files",
            "description": "Search for files by name on the computer.",
            "parameters": {
                "type": "object",
                "properties": {
                    "filename": {
                        "type": "string",
                        "description": "Full or partial filename to search for."
                    },
                    "directory": {
                        "type": "string",
                        "description": "Optional directory to search inside."
                    }
                },
                "required": ["filename"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "find_folder",
            "description": "Search for a folder by name on the computer.",
            "parameters": {
                "type": "object",
                "properties": {
                    "folder_name": {
                        "type": "string",
                        "description": "Full or partial folder name."
                    },
                    "directory": {
                        "type": "string",
                        "description": "Optional directory to search inside."
                    }
                },
                "required": ["folder_name"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "find_and_open_folder",
            "description": "Find a folder by name and open it in Windows Explorer. Use this when the user asks to open a folder by name without giving its full path.",
            "parameters": {
                "type": "object",
                "properties": {
                    "folder_name": {
                        "type": "string",
                        "description": "Full or partial folder name."
                    },
                    "directory": {
                        "type": "string",
                        "description": "Optional directory to search inside."
                    }
                },
                "required": ["folder_name"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "get_current_time",
            "description": "Get the current local time.",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "get_current_date",
            "description": "Get today's date.",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": []
            }
        }
    },
]


def execute_tool(name, arguments):

    if name == "open_app":
        return open_app(**arguments)

    elif name == "open_url":
        return open_url(**arguments)

    elif name == "search_web":
        return search_web(**arguments)

    elif name == "get_system_info":
        return get_system_info()

    elif name == "get_disk_space":
        return get_disk_space()

    elif name == "get_running_processes":
        return get_running_processes()

    elif name == "open_file":
        return open_file(**arguments)

    elif name == "list_directory":
        return list_directory(**arguments)

    elif name == "search_files":
        return search_files(**arguments)

    elif name == "find_folder":
        return find_folder(**arguments)

    elif name == "find_and_open_folder":
        return find_and_open_folder(**arguments)

    elif name == "get_current_time":
        return get_current_time()

    elif name == "get_current_date":
        return get_current_date()

    return f"Unknown tool: {name}"


def ask_cortana(messages):

    payload = {
        "model": MODEL,
        "messages": messages,
        "tools": TOOLS,
        "stream": False,
        "options": {
            "temperature": 0.4,
            "num_ctx": 2048,
            "num_predict": 256,
        },
    }

    response = requests.post(
        OLLAMA_URL,
        json=payload,
        timeout=120,
    )

    response.raise_for_status()

    return response.json()


def main():

    messages = [
        {
            "role": "system",
            "content": SYSTEM_PROMPT,
        }
    ]

    print()
    print("===================================")
    print("        CORTANA ONLINE")
    print("===================================")
    print()
    print("Type or use the microphone.")
    print()

    while True:

        try:
            mode = input(
                "[T]ype  [M]icrophone  [Q]uit: "
            ).strip().lower()

        except (KeyboardInterrupt, EOFError):

            print("\nGoodbye.")
            break

        if mode in {"q", "quit", "exit"}:

            print("Cortana: Goodbye.")
            break

        # -------------------------
        # Get user input
        # -------------------------

        if mode in {"m", "mic", "microphone"}:

            try:

                user_input = listen()

            except Exception as e:

                print(
                    f"Microphone error: {e}"
                )

                continue

        elif mode in {"t", "type", ""}:

            try:

                user_input = input(
                    "You: "
                ).strip()

            except (KeyboardInterrupt, EOFError):

                print("\nGoodbye.")
                break

        else:

            print(
                "Please choose T, M, or Q."
            )

            continue

        if not user_input:
            continue

        if user_input.lower() in {
            "exit",
            "quit",
            "goodbye",
        }:

            print("Cortana: Goodbye.")
            speak("Goodbye.")

            break

        messages.append(
            {
                "role": "user",
                "content": user_input,
            }
        )

        # -------------------------
        # Agent / Tool Loop
        # -------------------------

        while True:

            try:

                result = ask_cortana(
                    messages
                )

            except requests.exceptions.ConnectionError:

                reply = (
                    "I can't connect to Ollama. "
                    "Make sure Ollama is running."
                )

                print(
                    f"Cortana: {reply}"
                )

                speak(reply)

                break

            except Exception as e:

                reply = (
                    f"Something went wrong: {e}"
                )

                print(
                    f"Cortana: {reply}"
                )

                speak(reply)

                break

            message = result.get(
                "message",
                {}
            )

            tool_calls = message.get(
                "tool_calls",
                []
            )

            # -------------------------
            # Final response
            # -------------------------

            if not tool_calls:

                reply = message.get(
                    "content",
                    ""
                ).strip()

                messages.append(
                    {
                        "role": "assistant",
                        "content": reply,
                    }
                )

                print(
                    f"Cortana: {reply}"
                )

                # Always speak final response
                try:

                    speak(reply)

                except Exception as e:

                    print(
                        f"[TTS error: {e}]"
                    )

                print()

                break

            # -------------------------
            # Execute tools
            # -------------------------

            messages.append(message)

            for tool_call in tool_calls:

                function = tool_call.get(
                    "function",
                    {}
                )

                name = function.get(
                    "name"
                )

                arguments = function.get(
                    "arguments",
                    {}
                )

                print(
                    f"[Tool: {name}]"
                )

                try:

                    tool_result = execute_tool(
                        name,
                        arguments,
                    )

                except Exception as e:

                    tool_result = (
                        f"Tool execution failed: {e}"
                    )

                messages.append(
                    {
                        "role": "tool",
                        "content": str(
                            tool_result
                        ),
                    }
                )


if __name__ == "__main__":
    main()