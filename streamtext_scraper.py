import asyncio
from playwright.async_api import async_playwright
import json
import time
import argparse
from datetime import datetime

class StreamTextLiveListener:
    def __init__(self):
        self.browser = None
        self.page = None
        self.captions = []
        self.last_content = ""
        self.event_active = True
        
    async def start_browser(self, headless=True):
        """Initialize the browser and page"""
        self.playwright = await async_playwright().start()
        self.browser = await self.playwright.chromium.launch(headless=headless)
        self.page = await self.browser.new_page()
        
        # Set user agent and other headers
        await self.page.set_extra_http_headers({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
            'Accept-Language': 'en-US,en;q=0.5'
        })
        
    async def listen_to_live_event(self, url, max_duration_hours=4, check_interval=2):
        """
        Listen to a live StreamText event until it ends
        
        Args:
            url: StreamText event URL
            max_duration_hours: Maximum time to listen (safety limit)
            check_interval: How often to check for new content (seconds)
        """
        if not self.page:
            await self.start_browser()
            
        print(f"🎯 Starting live listener for: {url}")
        print(f"⏰ Max duration: {max_duration_hours} hours")
        print(f"🔄 Check interval: {check_interval} seconds")
        print("=" * 60)
        
        # Navigate to the event
        await self.page.goto(url, wait_until='networkidle')
        await asyncio.sleep(5)  # Let everything load
        
        # Find the content selectors based on previous inspection
        content_selectors = [
            'div[id*="text"]',
            'div[class*="text"]', 
            'div[id*="stream"]',
            'div[class*="stream"]',
            '#captions',
            '.caption-text',
            '.stream-text'
        ]
        
        start_time = time.time()
        max_duration_seconds = max_duration_hours * 3600
        no_change_count = 0
        max_no_change = 30  # Stop if no changes for 30 checks (about 1 minute)
        
        print("🚀 Listening for live captions...")
        
        while time.time() - start_time < max_duration_seconds:
            try:
                current_content = await self._get_current_content(content_selectors)
                
                if current_content and current_content != self.last_content:
                    # New content detected!
                    timestamp = time.time()
                    formatted_time = datetime.fromtimestamp(timestamp).strftime('%Y-%m-%d %H:%M:%S')
                    
                    # Determine what's new (just the new part, not the whole thing)
                    new_text = self._extract_new_content(current_content, self.last_content)
                    
                    caption_entry = {
                        'timestamp': timestamp,
                        'formatted_time': formatted_time,
                        'new_text': new_text,
                        'full_content_length': len(current_content),
                        'event_url': url
                    }
                    
                    self.captions.append(caption_entry)
                    self.last_content = current_content
                    no_change_count = 0
                    
                    print(f"📝 [{formatted_time}] New content: {new_text[:100]}...")
                    
                elif current_content:
                    # Same content, increment counter
                    no_change_count += 1
                    if no_change_count % 15 == 0:  # Every 30 seconds, show we're still listening
                        print(f"👂 Still listening... (no changes for {no_change_count * check_interval} seconds)")
                        
                else:
                    # No content found
                    no_change_count += 1
                    if no_change_count == 1:
                        print("⚠️  No content detected yet, waiting for event to start...")
                
                # Check if event seems to have ended
                if no_change_count >= max_no_change and len(self.captions) > 0:
                    print(f"🏁 No new content for {max_no_change * check_interval} seconds. Event might have ended.")
                    break
                    
            except Exception as e:
                print(f"❌ Error during listening: {e}")
                await asyncio.sleep(check_interval)
                continue
            
            await asyncio.sleep(check_interval)
        
        # Event finished or timed out
        total_time = time.time() - start_time
        print("=" * 60)
        print(f"🎉 Event listening completed!")
        print(f"⏱️  Total duration: {total_time/60:.1f} minutes")
        print(f"📊 Captured {len(self.captions)} caption updates")
        
        return self._compile_final_output()
    
    async def _get_current_content(self, selectors):
        """Get current content from the page"""
        for selector in selectors:
            try:
                element = await self.page.query_selector(selector)
                if element:
                    content = await element.inner_text()
                    if content and content.strip():
                        return content.strip()
            except:
                continue
        return None
    
    def _extract_new_content(self, current, previous):
        """Extract only the new part of the content"""
        if not previous:
            return current[:200] + "..." if len(current) > 200 else current
        
        if current.startswith(previous):
            # New content was appended
            new_part = current[len(previous):].strip()
            return new_part[:200] + "..." if len(new_part) > 200 else new_part
        else:
            # Content changed completely or partially
            return f"[CONTENT UPDATED] {current[:200]}..." if len(current) > 200 else current
    
    def _compile_final_output(self):
        """Compile the final output with full transcript"""
        if not self.captions:
            return {
                'event_status': 'no_content_captured',
                'total_entries': 0,
                'full_transcript': '',
                'timeline': []
            }
        
        # The last entry should have the complete content
        full_transcript = self.last_content
        
        return {
            'event_status': 'completed',
            'total_entries': len(self.captions),
            'start_time': self.captions[0]['formatted_time'] if self.captions else None,
            'end_time': self.captions[-1]['formatted_time'] if self.captions else None,
            'full_transcript': full_transcript,
            'timeline': self.captions,
            'transcript_length': len(full_transcript),
            'event_url': self.captions[0]['event_url'] if self.captions else None
        }
    
    async def save_output(self, output, filename_prefix="streamtext_event"):
        """Save the output to files"""
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        
        # Save complete JSON output
        json_filename = f"{filename_prefix}_{timestamp}.json"
        with open(json_filename, 'w', encoding='utf-8') as f:
            json.dump(output, f, indent=2, ensure_ascii=False)
        
        # Save just the transcript as text
        txt_filename = f"{filename_prefix}_{timestamp}.txt"
        with open(txt_filename, 'w', encoding='utf-8') as f:
            f.write(f"StreamText Event Transcript\n")
            f.write(f"Event URL: {output.get('event_url', 'Unknown')}\n")
            f.write(f"Start Time: {output.get('start_time', 'Unknown')}\n")
            f.write(f"End Time: {output.get('end_time', 'Unknown')}\n")
            f.write(f"Total Updates: {output.get('total_entries', 0)}\n")
            f.write("=" * 60 + "\n\n")
            f.write(output.get('full_transcript', ''))
        
        print(f"💾 Output saved:")
        print(f"   📄 Complete data: {json_filename}")
        print(f"   📝 Transcript only: {txt_filename}")
        
        return json_filename, txt_filename
    
    async def close(self):
        """Clean up resources"""
        if self.browser:
            await self.browser.close()
        if hasattr(self, 'playwright'):
            await self.playwright.stop()

async def main():
    parser = argparse.ArgumentParser(description='Listen to StreamText live events')
    parser.add_argument('url', help='StreamText event URL')
    parser.add_argument('--max-hours', type=float, default=4.0, help='Maximum hours to listen (default: 4)')
    parser.add_argument('--interval', type=int, default=2, help='Check interval in seconds (default: 2)')
    parser.add_argument('--headless', action='store_true', help='Run in headless mode (no browser window)')
    
    args = parser.parse_args()
    
    listener = StreamTextLiveListener()
    
    try:
        # Start listening to the live event
        output = await listener.listen_to_live_event(
            url=args.url,
            max_duration_hours=args.max_hours,
            check_interval=args.interval
        )
        
        # Save the results
        await listener.save_output(output)
        
        # Print summary
        print("\n" + "=" * 60)
        print("📋 EVENT SUMMARY:")
        print(f"   Status: {output['event_status']}")
        print(f"   Duration: {output.get('start_time')} → {output.get('end_time')}")
        print(f"   Updates captured: {output['total_entries']}")
        print(f"   Transcript length: {output.get('transcript_length', 0):,} characters")
        
        if output['full_transcript']:
            print(f"\n📖 TRANSCRIPT PREVIEW:")
            preview = output['full_transcript'][:300]
            print(f"   {preview}...")
        
    except KeyboardInterrupt:
        print("\n⚠️  Interrupted by user. Saving current progress...")
        if listener.captions:
            output = listener._compile_final_output()
            await listener.save_output(output, "streamtext_interrupted")
    
    finally:
        await listener.close()

if __name__ == "__main__":
    # Usage examples:
    # python streamtext_live_listener.py "https://www.streamtext.net/player/?event=ihaveadream"
    # python streamtext_live_listener.py "https://www.streamtext.net/player/?event=meeting2024" --max-hours 2 --interval 1
    asyncio.run(main())