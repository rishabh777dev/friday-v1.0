"""
Alternative agent using OpenAI Realtime API (more stable than Google Gemini)
Use this if you encounter Google Gemini model compatibility issues.

To use this instead:
1. Set OPENAI_API_KEY in your .env file
2. Rename this file to agent.py (backup the original first)
3. Or create a new entry point that uses OpenAI
"""

from dotenv import load_dotenv
from datetime import datetime
from livekit import agents, rtc
from livekit.agents import AgentServer, AgentSession, Agent, RunContext, function_tool, room_io
import os
from livekit.plugins import noise_cancellation, openai
from prompts.instructions import AGENT_INSTRUCTION, SESSION_INSTRUCTION
from tools.system_tools import get_weather, send_email
from skills.system_control.open_app import open_app, close_app
from skills.system_control.folder_file import folder_file
from skills.system_control.scroll import scroll
# Import all your tools here...

load_dotenv()


@function_tool()
async def get_datetime(context: RunContext) -> str:
    """Get the current date and time"""
    current = datetime.now()
    date_str = current.strftime("%B %d, %Y")
    time_str = current.strftime("%I:%M %p")
    return f"The current date is {date_str} and the time is {time_str}"


class Assistant(Agent):
    def __init__(self) -> None:
        # Load user data
        user_data_text = ""
        try:
            base_dir = os.path.dirname(os.path.dirname(__file__))
            user_data_path = os.path.join(base_dir, "prompts", "user_data.txt")
            if os.path.exists(user_data_path):
                with open(user_data_path, "r", encoding="utf-8") as f:
                    user_data_text = f.read().strip()
        except Exception:
            user_data_text = ""

        combined_instructions = AGENT_INSTRUCTION
        if user_data_text:
            combined_instructions = f"{AGENT_INSTRUCTION}\n\n# User Data (read-only for context)\n{user_data_text}"

        super().__init__(
            instructions=combined_instructions,
            tools=[
                get_weather,
                send_email,
                close_app,
                open_app,
                folder_file,
                get_datetime,
                scroll,
                # Add all your tools here...
            ],
        )


server = AgentServer()


@server.rtc_session()
async def my_agent(ctx: agents.JobContext):
    """Agent using OpenAI Realtime API (more stable)"""
    
    # Check for OpenAI API key
    openai_api_key = os.getenv("OPENAI_API_KEY")
    if not openai_api_key:
        raise RuntimeError(
            "OPENAI_API_KEY not found. "
            "Set it in your .env file. Get one from: https://platform.openai.com/api-keys"
        )
    
    # Create OpenAI Realtime model
    llm_model = openai.realtime.RealtimeModel(
        voice="coral"  # Options: alloy, echo, fable, onyx, nova, shimmer, coral, etc.
    )
    
    # Create session
    session = AgentSession(llm=llm_model)
    
    # Start the session
    await session.start(
        room=ctx.room,
        agent=Assistant(),
        room_options=room_io.RoomOptions(
            audio_input=room_io.AudioInputOptions(
                noise_cancellation=lambda params: (
                    noise_cancellation.BVCTelephony() 
                    if params.participant.kind == rtc.ParticipantKind.PARTICIPANT_KIND_SIP 
                    else noise_cancellation.BVC()
                ),
            ),
            video_enabled=True,
        ),
    )
    
    # Generate initial greeting
    await session.generate_reply(
        instructions=SESSION_INSTRUCTION,
    )


if __name__ == "__main__":
    agents.cli.run_app(server)
