from textwrap import dedent
from agno.agent import Agent
from agno.tools.serpapi import SerpApiTools
import streamlit as st
import re
from agno.models.google import Gemini
from icalendar import Calendar, Event
from datetime import datetime, timedelta

# ------------------ Utility Function ------------------ #
def build_calendar_file(itinerary_text: str, trip_start: datetime.date = None) -> bytes:
    """
    Convert itinerary text into an ICS calendar file.

    Args:
        itinerary_text: The itinerary description text
        trip_start: Starting date for the trip (as date or datetime, defaults to today)

    Returns:
        bytes: Calendar file data
    """
    calendar = Calendar()
    calendar.add("prodid", "-//Smart Trip Scheduler//demo//")
    calendar.add("version", "2.0")

    if trip_start is None:
        trip_start = datetime.today().date()  # always work with date

    # Ensure trip_start is a datetime.date
    if isinstance(trip_start, datetime):
        trip_start = trip_start.date()

    # Match itinerary text by "Day X"
    pattern = re.compile(r"Day (\d+)[:\s]+(.*?)(?=Day \d+|$)", re.DOTALL)
    extracted_days = pattern.findall(itinerary_text)

    if not extracted_days:
        event = Event()
        event.add("summary", "Full Travel Plan")
        event.add("description", itinerary_text)
        event.add("dtstart", trip_start)
        event.add("dtend", trip_start)
        event.add("dtstamp", datetime.now())
        calendar.add_component(event)
    else:
        for day_index, agenda in extracted_days:
            day_index = int(day_index)
            current_day = trip_start + timedelta(days=day_index - 1)

            event = Event()
            event.add("summary", f"Day {day_index} Agenda")
            event.add("description", agenda.strip())
            event.add("dtstart", current_day)
            event.add("dtend", current_day)
            event.add("dtstamp", datetime.now())
            calendar.add_component(event)

    return calendar.to_ical()


def safe_trim(text: str, max_chars: int = 6000) -> str:
    """Ensure text doesn't exceed model input limits."""
    return text[:max_chars]

# ------------------ Streamlit Frontend ------------------ #
st.set_page_config(page_title="Smart Travel Companion", page_icon="✈️")
st.header("Smart Travel Companion ✈️")
st.markdown("Your AI-powered buddy to research, design, and download a complete travel plan.")

# Maintain session storage
if "trip_plan" not in st.session_state:
    st.session_state.trip_plan = None

# Authentication Inputs
col_api1, col_api2 = st.columns(2)
with col_api1:
    gemini_key = st.text_input("🔑 Provide your Gemini Key", type="password")
with col_api2:
    serp_key = st.text_input("🔎 Provide SerpAPI Key", type="password")


user_budget = st.number_input("💰 What's your approximate budget (in Rupees)?", min_value=8000, max_value=1000000, value=8000)

if gemini_key and serp_key:
    search_agent = Agent(
        name="Destination Finder",
        role="Scans the web for activities, hotels, and attractions based on user input",
        model=Gemini(id="gemini-2.5-flash", api_key=gemini_key),
        description=dedent(
            """\
            You are a travel search expert. 
            Given a location, number of days and Expected travel date or month, generate queries for travel activities and hotels.
            Perform searches and return only the most relevant items.
            Summarize all these information like that it will be under the token limit of 5000 without lossing any data and facts.
            """
        ),
        instructions=[
            "Create 3 search queries based on destination, trip length and Expected travel date or month.",
            "Use `search_google` to fetch results.",
            "From all results, summarize and provide the **10 most useful recommendations**.",
            "Summarize all these information like that it will be under the token limit of 5000 without lossing any data and facts."
        ],
        tools=[SerpApiTools(api_key=serp_key)],
        add_datetime_to_instructions=True,
    )
    
    summarizer_agent = Agent(
        name="Summarizer",
        role="Condenses large text into concise summary without losing facts",
        model=Gemini(id="gemini-2.5-flash", api_key=gemini_key),
        description="Summarize travel research results while preserving accuracy and staying under 5000 tokens.",
        instructions=[
            "Remove unnecessary content from the search result. Only consider the content which is related to trip or travel."
            "Condense the text into clear bullet points.",
            "Keep important facts, numbers, names, and places.",
            "Make sure final output fits under 5000 tokens."
        ],
    )


    itinerary_agent = Agent(
        name="Itinerary Builder",
        role="Designs a travel plan using research insights",
        model=Gemini(id="gemini-2.5-flash", api_key=gemini_key),
        description=dedent(
            """\
            You are a professional travel planner. 
            Use the destination, duration, Expected travel date or month, research results, and budget info 
            to create a user-friendly itinerary.
            """
        ),
        instructions=[
            "Take into account the destination, trip length, Expected travel date or month, and research results.",
            "Create a detailed but engaging day-by-day plan.",
            "Ensure clarity, structure, and realistic suggestions.",
            "Avoid false information and ensure sources are clear.",
        ],
        add_datetime_to_instructions=True,
    )

    # User trip details
    col_input1, col_input2 = st.columns(2)
    with col_input1:
        location = st.text_input("📍 Destination")
        expected_date_or_month=st.date_input("📅 Expected travel date or month",value=datetime.today())
    with col_input2:
        trip_days = st.slider("📅 Number of Days", min_value=1, max_value=30, value=5)
        
    if st.button("🚀 Generate My Travel Plan"):
        with st.spinner("🔍 Gathering destination insights..."):
            results = search_agent.run(
                f"Explore {location} with this expected date {expected_date_or_month} for a {trip_days}-day trip with a budget of {user_budget} Rupees.",
                stream=False
            )
            trimmed_results = safe_trim(results.content)
            st.success("✅ Research Done")
        with st.spinner("Summarizing response"):
                summary_response = summarizer_agent.run(
                f"Summarize the following travel research:\n\n{trimmed_results}",
                stream=False
            )
        summarized_response = summary_response
        with st.spinner("📝 Building your custom itinerary..."):
            plan_prompt = f"""
            Destination: {location}
            Expected travel date or month: {expected_date_or_month}
            Duration: {trip_days} days
            Budget: {user_budget} Rupees
            Research Data: {summarized_response.content}
            """
            final_plan = itinerary_agent.run(plan_prompt, stream=False)
            st.session_state.trip_plan = final_plan.content
    
            st.subheader("✨ Your Itinerary")
            st.write(final_plan.content)

        if st.session_state.trip_plan:
            calendar_file = build_calendar_file(st.session_state.trip_plan,expected_date_or_month)
            st.download_button(
                label="📂 Download Itinerary (.ics)",
                data=calendar_file,
                file_name="my_trip_schedule.ics",
                mime="text/calendar",
            )
