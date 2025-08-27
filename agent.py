import os
import json
from dotenv import load_dotenv
from smolagents import ToolCollection, CodeAgent, LiteLLMModel
from mcp import StdioServerParameters

def main():
    # Load environment variables
    try:
        load_dotenv()
    except Exception:
        pass

    # Verify required environment variables for our camera detection MCP server
    SUPABASE_DIRECT_CONNECTION = os.environ.get("SUPABASE_DIRECT_CONNECTION")
    if not SUPABASE_DIRECT_CONNECTION:
        print("Error: SUPABASE_DIRECT_CONNECTION must be set in the environment.")
        print("Add your Supabase connection string to your .env file.")
        return

    print("🚦 Welcome to the San Francisco Traffic & Safety Assistant!")
    print("Ask me about current traffic conditions, safe routes, busy areas, and more!")
    print("Examples:")
    print("  - Is it safe to bike around Columbus and Lombard right now?")
    print("  - What are the quietest streets for walking?")
    print("  - How busy is the Grant and Green area compared to usual?")
    print("  - Show me activity trends for the last few hours")
    print("  - Create a chart of current traffic activity")
    print()

    # Configure our Camera Detection MCP server
    current_dir = os.path.dirname(os.path.abspath(__file__))
    print("🔌 Starting Camera Detection MCP server...")
    server_params = StdioServerParameters(
        command="python",
        args=["mcp_server.py"],
        cwd=current_dir,
        env=os.environ.copy(),
    )

    # Initialize the LLM model (Anthropic Claude)
    model = LiteLLMModel(model_id="anthropic/claude-3-5-sonnet-20241022")

    # Load MCP tools and run agent
    try:
        with ToolCollection.from_mcp(server_params, trust_remote_code=True) as tool_collection:
            print("✅ Loaded tools:", [t.name for t in tool_collection.tools])
            
            agent = CodeAgent(
                tools=tool_collection.tools,
                model=model,
                add_base_tools=True,
                additional_authorized_imports=["json", "datetime", "matplotlib", "pandas", "numpy", "matplotlib.pyplot", "seaborn"],
                name="traffic_safety_agent",
                description="San Francisco Traffic & Safety Assistant using real-time camera detection data with Python visualization capabilities",
            )

            print("\n🤖 Agent ready! Type your questions (or 'quit' to exit)")
            print("💡 The agent can now create beautiful Python charts and save them as PNG files!")
            print()
            
            # Interactive chat loop
            while True:
                try:
                    user_input = input("👤 You: ").strip()
                    
                    if user_input.lower() in ['quit', 'exit', 'bye']:
                        print("👋 Thanks for using the Traffic & Safety Assistant!")
                        break
                    
                    if not user_input:
                        continue
                    
                    # Enhanced system prompt for traffic/safety assistance
                    enhanced_prompt = f"""You are a helpful San Francisco Traffic & Safety Assistant with access to real-time camera detection data from street cameras around the city.

AVAILABLE TOOLS:
- get_current_traffic: Get current traffic/activity conditions
- get_historical_patterns: Get historical activity patterns  
- compare_current_vs_typical: Compare current vs historical data
- find_busy_quiet_areas: Find busiest/quietest areas
- get_activity_trends: Get recent activity trends
- query_detections: Custom database queries
- create_chart: Create Python visualizations (bar, line, scatter, pie charts)

USER QUESTION: {user_input}

Your goal: Provide helpful, accurate information about traffic conditions, safety for biking/walking, area recommendations, and activity patterns. Use the appropriate tools to gather data, then provide a clear, friendly response with specific insights and recommendations.

VISUALIZATION CAPABILITIES:
- When users ask to "show", "visualize", "chart", or "plot" data, use the create_chart tool
- Support plot types: 'bar', 'line', 'scatter', 'pie', 'trend', 'timeline'
- Charts are saved as PNG files in the visualizations/ directory
- Always include informative titles and appropriate data from your queries

When discussing safety:
- Higher car/truck counts = more traffic, potentially less safe for biking
- More pedestrians might indicate safer, busier areas
- Compare current vs typical patterns to identify unusual conditions
- Consider time of day and location context

Be conversational and practical in your responses."""

                    print("🔍 Analyzing current conditions...")
                    result = agent.run(enhanced_prompt)
                    print(f"🤖 Assistant: {result}\n")
                    
                except KeyboardInterrupt:
                    print("\n👋 Thanks for using the Traffic & Safety Assistant!")
                    break
                except Exception as e:
                    print(f"❌ Error: {e}\n")
                    
    except Exception as e:
        print(f"❌ Failed to start MCP server: {e}")
        print("Make sure your .env file contains SUPABASE_DIRECT_CONNECTION")
        print("And that the mcp_server.py is working properly.")

if __name__ == "__main__":
    main()