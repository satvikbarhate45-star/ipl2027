"""
Management command to seed the curated Top 170 All-Time IPL (2008–2026) players:
  - BAT  (56): All-time run leaders + IPL 2025/2026 batting icons
  - WK   (25): Legendary captains/keepers + explosive modern finishers
  - AR   (42): Iconic MVPs + premier seam/spin all-rounders
  - BOWL (47): All-time wicket-takers + Purple Cap & express pace stars
Total: 170 players (10 teams x 15 max = 150 + 20 buffer).

Idempotent: uses update_or_create by name and safely deletes unreferenced old filler
players not present in the curated 170-player pool without breaking existing rooms.
"""
from decimal import Decimal
from django.core.management.base import BaseCommand
from auction.models import AuctionRoom, Bid, Player, RoomPlayer, TeamVote

# Tuple format:
# (rank, name, role, country, is_overseas, prev_team, star, bat, bowl, base_price_cr, projected_cr, stats)
PLAYERS_DATA = [
    # --- BATTERS (56) ---
    (1, "Virat Kohli", "BAT", "India", False, "RCB", 98, 99, 18, 2.00, 24.00, "All-Time #1 Runs (9200+) | 2026 Final POTM"),
    (2, "AB de Villiers", "BAT", "South Africa", True, "RCB", 97, 98, 12, 2.00, 22.00, "Mr. 360° Legend | 5162 Runs | SR 151.7"),
    (3, "Chris Gayle", "BAT", "West Indies", True, "RCB", 96, 98, 42, 2.00, 20.50, "Universe Boss | 357 Sixes | HS 175*"),
    (4, "David Warner", "BAT", "Australia", True, "SRH", 95, 96, 12, 2.00, 19.50, "3x Orange Cap | 6565 IPL Runs"),
    (5, "Rohit Sharma", "BAT", "India", False, "MI", 94, 95, 22, 2.00, 18.00, "5x Title Captain | 6628+ Runs"),
    (6, "Suresh Raina", "BAT", "India", False, "CSK", 94, 95, 44, 2.00, 18.00, "Mr. IPL | 5528 Runs | 4x Champion"),
    (7, "Suryakumar Yadav", "BAT", "India", False, "MI", 96, 97, 12, 2.00, 21.00, "2025 MVP (717 Runs) | 360° Dominator"),
    (8, "Shikhar Dhawan", "BAT", "India", False, "PBKS", 92, 93, 12, 2.00, 16.00, "6769 Runs | All-Time #2 IPL Scorer"),
    (9, "Yashasvi Jaiswal", "BAT", "India", False, "RR", 93, 94, 15, 2.00, 18.50, "Explosive Opener | SR 150+"),
    (10, "Travis Head", "BAT", "Australia", True, "SRH", 93, 95, 38, 2.00, 18.00, "Fearless Opener | SR 175+"),
    (11, "Shubman Gill", "BAT", "India", False, "GT", 92, 93, 12, 2.00, 17.50, "Orange Cap Icon | 2026 Finalist Skipper"),
    (12, "Sai Sudharsan", "BAT", "India", False, "GT", 92, 93, 12, 2.00, 17.00, "2025 Orange Cap (759 Runs) | Avg 47+"),
    (13, "Vaibhav Sooryavanshi", "BAT", "India", False, "RR", 93, 95, 10, 2.00, 19.00, "2026 Orange Cap & MVP (776 Runs, SR 237!)"),
    (14, "Ruturaj Gaikwad", "BAT", "India", False, "CSK", 90, 91, 10, 2.00, 15.50, "Orange Cap Winner | Stylish Anchor"),
    (15, "Shreyas Iyer", "BAT", "India", False, "PBKS", 89, 90, 12, 2.00, 16.00, "Title-Winning Skipper | Spin Basher"),
    (16, "Abhishek Sharma", "BAT", "India", False, "SRH", 90, 91, 52, 2.00, 15.00, "Powerplay Six-Hitter | SR 170+"),
    (17, "Rinku Singh", "BAT", "India", False, "KKR", 89, 90, 14, 1.50, 13.50, "Clutch Finisher | Ice-Cold Chases"),
    (18, "Tilak Varma", "BAT", "India", False, "MI", 88, 89, 32, 1.50, 13.00, "Middle-Order Left-Hander | Composed"),
    (19, "Rajat Patidar", "BAT", "India", False, "RCB", 88, 89, 10, 1.50, 12.50, "RCB Title Leader | Spin Destroyer"),
    (20, "Faf du Plessis", "BAT", "South Africa", True, "RCB", 88, 89, 12, 1.50, 11.50, "4500+ Runs | Elite Opener & Captain"),
    (21, "Gautam Gambhir", "BAT", "India", False, "KKR", 88, 89, 10, 1.50, 12.00, "2x Title Captain | 4217 IPL Runs"),
    (22, "Virender Sehwag", "BAT", "India", False, "DC", 88, 90, 32, 1.50, 11.50, "Fearless Pioneer | SR 155+"),
    (23, "Michael Hussey", "BAT", "Australia", True, "CSK", 88, 89, 10, 1.50, 11.00, "Mr. Cricket | Orange Cap Legend"),
    (24, "Matthew Hayden", "BAT", "Australia", True, "CSK", 87, 89, 10, 1.50, 10.50, "Orange Cap Icon | Powerplay Enforcer"),
    (25, "David Miller", "BAT", "South Africa", True, "GT", 86, 88, 10, 1.50, 9.50, "Killer Miller | Proven IPL Finisher"),
    (26, "Shivam Dube", "BAT", "India", False, "CSK", 86, 88, 46, 1.50, 11.00, "Six-Hitting Enforcer vs Spin"),
    (27, "Tristan Stubbs", "BAT", "South Africa", True, "DC", 87, 88, 36, 1.50, 11.50, "Dynamic Finisher | SR 175+"),
    (28, "Kane Williamson", "BAT", "New Zealand", True, "SRH", 86, 87, 16, 1.50, 9.50, "Orange Cap Winner | Calm Skipper"),
    (29, "Shimron Hetmyer", "BAT", "West Indies", True, "RR", 84, 86, 10, 1.50, 9.50, "Explosive Left-Hand Death Finisher"),
    (30, "Tim David", "BAT", "Australia", True, "RCB", 85, 87, 22, 1.50, 9.00, "Towering Six-Hitter at Death"),
    (31, "Ambati Rayudu", "BAT", "India", False, "CSK", 85, 86, 10, 1.50, 8.50, "6x IPL Champion | 4348 Runs"),
    (32, "Shaun Marsh", "BAT", "Australia", True, "PBKS", 84, 86, 12, 1.00, 7.50, "Inaugural Orange Cap Winner"),
    (33, "Ajinkya Rahane", "BAT", "India", False, "KKR", 82, 84, 10, 1.00, 6.50, "4600+ Runs | Classic Strokeplay"),
    (34, "Murali Vijay", "BAT", "India", False, "CSK", 80, 82, 16, 1.00, 5.50, "Big-Match Opener | 2 IPL Hundreds"),
    (35, "Devon Conway", "BAT", "New Zealand", True, "CSK", 83, 85, 10, 1.00, 7.00, "2023 Final POTM | Left-Hand Opener"),
    (36, "Aiden Markram", "BAT", "South Africa", True, "LSG", 83, 84, 48, 1.00, 7.00, "Middle-Order Anchor & Captain Option"),
    (37, "Harry Brook", "BAT", "England", True, "DC", 83, 85, 20, 1.00, 7.50, "IPL Centurion | Clean Ball-Striker"),
    (38, "Nitish Rana", "BAT", "India", False, "RR", 82, 83, 42, 1.00, 6.50, "Left-Hand Spin Hitter & Part-Time Spin"),
    (39, "Shashank Singh", "BAT", "India", False, "PBKS", 82, 84, 28, 1.00, 6.50, "Reliable High-SR Finisher"),
    (40, "Rahul Tripathi", "BAT", "India", False, "CSK", 81, 82, 12, 1.00, 5.50, "Fearless No.3 | High Tempo"),
    (41, "Mayank Agarwal", "BAT", "India", False, "SRH", 80, 82, 12, 1.00, 5.00, "Proven IPL Opener | 2600+ Runs"),
    (42, "Manish Pandey", "BAT", "India", False, "KKR", 79, 81, 10, 1.00, 4.50, "First Indian IPL Centurion | 3800+ Runs"),
    (43, "Dewald Brevis", "BAT", "South Africa", True, "CSK", 82, 84, 34, 1.00, 7.00, "Young Dynamic Power Hitter"),
    (44, "Jake Fraser-McGurk", "BAT", "Australia", True, "DC", 82, 85, 10, 1.00, 7.50, "All-Out Powerplay Aggressor"),
    (45, "Rovman Powell", "BAT", "West Indies", True, "KKR", 80, 82, 28, 1.00, 5.50, "Powerful Back-End Striker"),
    (46, "Sherfane Rutherford", "BAT", "West Indies", True, "GT", 81, 83, 28, 1.00, 5.75, "Left-Hand Finisher | SR 145+"),
    (47, "Glenn Phillips", "BAT", "New Zealand", True, "GT", 84, 86, 44, 1.00, 7.50, "360° Striker | Gun Fielder & Off-Spin"),
    (48, "Devdutt Padikkal", "BAT", "India", False, "RCB", 79, 81, 10, 0.75, 4.75, "Left-Handed Top-Order Centurion"),
    (49, "Angkrish Raghuvanshi", "BAT", "India", False, "KKR", 80, 82, 18, 0.75, 5.50, "Breakout Indian Top-Order Talent"),
    (50, "Nehal Wadhera", "BAT", "India", False, "PBKS", 79, 81, 24, 0.75, 4.75, "Crisp Left-Hand Middle-Order Bat"),
    (51, "Ashutosh Sharma", "BAT", "India", False, "DC", 81, 83, 18, 0.75, 5.75, "Fearless Finisher | 360° Power"),
    (52, "Ayush Badoni", "BAT", "India", False, "LSG", 80, 82, 32, 0.75, 5.25, "Clutch Finisher | Innovative Shot-Maker"),
    (53, "Naman Dhir", "BAT", "India", False, "MI", 80, 82, 38, 0.75, 5.25, "Hard-Hitting Top-Order Bat"),
    (54, "Priyansh Arya", "BAT", "India", False, "PBKS", 80, 82, 12, 0.75, 5.00, "Explosive Left-Hand Powerplay Opener"),
    (55, "Prithvi Shaw", "BAT", "India", False, "DC", 78, 81, 10, 0.75, 4.25, "Explosive Powerplay Boundary Hitter"),
    (56, "Sameer Rizvi", "BAT", "India", False, "DC", 77, 79, 16, 0.50, 3.75, "Emerging Young Six-Hitter vs Spin"),

    # --- WICKETKEEPERS (25) ---
    (57, "MS Dhoni", "WK", "India", False, "CSK", 96, 93, 10, 2.00, 19.00, "5x IPL Champion | Greatest Captain & Finisher"),
    (58, "Rishabh Pant", "WK", "India", False, "LSG", 93, 94, 10, 2.00, 19.50, "Match-Winning Keeper-Captain"),
    (59, "Jos Buttler", "WK", "England", True, "GT", 94, 96, 10, 2.00, 18.50, "Orange Cap Icon | 7 IPL Hundreds"),
    (60, "Heinrich Klaasen", "WK", "South Africa", True, "SRH", 94, 96, 10, 2.00, 19.00, "Best Spin Hitter in T20 | SR 175+"),
    (61, "Nicholas Pooran", "WK", "West Indies", True, "LSG", 92, 94, 10, 2.00, 18.00, "Brutal Six-Machine | 2025 Most Sixes"),
    (62, "KL Rahul", "WK", "India", False, "DC", 91, 92, 10, 2.00, 16.00, "4600+ Runs | Orange Cap Winner"),
    (63, "Sanju Samson", "WK", "India", False, "RR", 91, 92, 10, 2.00, 16.50, "Stylish Keeper-Captain | SR 140+"),
    (64, "Adam Gilchrist", "WK", "Australia", True, "SRH", 91, 93, 10, 2.00, 15.00, "Title-Winning Skipper | 2 IPL Hundreds"),
    (65, "Brendon McCullum", "WK", "New Zealand", True, "KKR", 87, 89, 10, 1.50, 10.50, "Iconic 158* Opener | Fearless Start"),
    (66, "Quinton de Kock", "WK", "South Africa", True, "KKR", 87, 88, 10, 1.50, 10.00, "3100+ Runs | Proven Left-Hand Opener"),
    (67, "Ishan Kishan", "WK", "India", False, "SRH", 86, 88, 10, 1.50, 11.50, "Aggressive Left-Hand Opener-WK"),
    (68, "Phil Salt", "WK", "England", True, "RCB", 88, 90, 10, 1.50, 12.50, "Explosive Powerplay Blitzkrieg"),
    (69, "Dinesh Karthik", "WK", "India", False, "RCB", 86, 87, 10, 1.50, 9.50, "4842 Runs | Iconic Death-Overs Finisher"),
    (70, "Robin Uthappa", "WK", "India", False, "KKR", 85, 86, 10, 1.50, 9.00, "Orange Cap Icon | 4952 IPL Runs"),
    (71, "Jonny Bairstow", "WK", "England", True, "PBKS", 84, 86, 10, 1.50, 8.00, "Explosive Powerplay Opener-WK"),
    (72, "Kartik Sharma", "WK", "India", False, "CSK", 85, 87, 10, 1.50, 13.50, "2026 Record ₹14.20 Cr Uncapped WK Buy"),
    (73, "Dhruv Jurel", "WK", "India", False, "RR", 83, 84, 10, 1.00, 8.50, "Composure Under Pressure | Safe Gloves"),
    (74, "Jitesh Sharma", "WK", "India", False, "RCB", 82, 84, 10, 1.00, 7.50, "Dynamic Death-Overs Keeper"),
    (75, "Wriddhiman Saha", "WK", "India", False, "GT", 80, 81, 10, 1.00, 5.50, "IPL Final Centurion | Safe Keeper"),
    (76, "Prabhsimran Singh", "WK", "India", False, "PBKS", 82, 84, 10, 1.00, 6.75, "Aggressive Indian Opener-WK"),
    (77, "Josh Inglis", "WK", "Australia", True, "PBKS", 82, 84, 10, 1.00, 6.50, "Smart 360° Australian Keeper"),
    (78, "Ryan Rickelton", "WK", "South Africa", True, "MI", 81, 83, 10, 0.75, 5.50, "Crisp South African Top-Order WK"),
    (79, "Rahmanullah Gurbaz", "WK", "Afghanistan", True, "KKR", 79, 81, 10, 0.75, 4.50, "Fearless Powerplay Striker-WK"),
    (80, "Abishek Porel", "WK", "India", False, "DC", 80, 82, 10, 0.75, 5.00, "Fearless Left-Hand Keeper-Opener"),
    (81, "Anuj Rawat", "WK", "India", False, "GT", 77, 79, 10, 0.50, 3.25, "Athletic Young Indian Keeper-Bat"),

    # --- ALL-ROUNDERS (42) ---
    (82, "Hardik Pandya", "AR", "India", False, "MI", 96, 91, 86, 2.00, 21.00, "Premier Pace AR | 5x IPL Champion"),
    (83, "Sunil Narine", "AR", "West Indies", True, "KKR", 96, 85, 94, 2.00, 19.50, "3x MVP Legend | 180+ Wkts + Opener"),
    (84, "Andre Russell", "AR", "West Indies", True, "KKR", 94, 95, 80, 2.00, 18.00, "2x MVP | SR 175+ & 115+ Wickets"),
    (85, "Ravindra Jadeja", "AR", "India", False, "CSK", 94, 83, 90, 2.00, 17.50, "3D Icon | 160+ Wkts + 2900+ Runs"),
    (86, "Kieron Pollard", "AR", "West Indies", True, "MI", 93, 92, 74, 2.00, 16.50, "5x Champion | MI Clutch Legend"),
    (87, "Shane Watson", "AR", "Australia", True, "CSK", 93, 92, 82, 2.00, 16.50, "2x MVP | 3874 Runs & 92 Wickets"),
    (88, "Dwayne Bravo", "AR", "West Indies", True, "CSK", 93, 74, 92, 2.00, 16.00, "2x Purple Cap | 183 All-Time Wickets"),
    (89, "Cameron Green", "AR", "Australia", True, "KKR", 92, 89, 82, 2.00, 21.50, "2026 Record ₹25.20 Cr Buy | Pace AR"),
    (90, "Axar Patel", "AR", "India", False, "DC", 91, 82, 90, 2.00, 16.00, "Elite Control + Clutch Batting"),
    (91, "Pat Cummins", "AR", "Australia", True, "SRH", 91, 68, 92, 2.00, 16.50, "Ice-Cool Leader | Seam Variations"),
    (92, "Yuvraj Singh", "AR", "India", False, "PBKS", 89, 90, 66, 2.00, 13.00, "Iconic Six-Hitter & Handy Left-Arm Spin"),
    (93, "Ben Stokes", "AR", "England", True, "RR", 89, 86, 78, 1.50, 12.50, "2017 MVP | Big-Game Superstar"),
    (94, "Glenn Maxwell", "AR", "Australia", True, "PBKS", 88, 90, 68, 1.50, 11.50, "X-Factor Showman | 2700+ Runs"),
    (95, "Liam Livingstone", "AR", "England", True, "SRH", 88, 90, 72, 1.50, 13.00, "2026 ₹13 Cr SRH Buy | Monster Sixes"),
    (96, "Nitish Kumar Reddy", "AR", "India", False, "SRH", 87, 84, 78, 1.50, 12.50, "Rising Indian Pace All-Rounder Star"),
    (97, "Venkatesh Iyer", "AR", "India", False, "KKR", 86, 87, 64, 1.50, 12.00, "Playoff Specialist | Clean Striker"),
    (98, "Riyan Parag", "AR", "India", False, "RR", 87, 86, 68, 1.50, 12.00, "Explosive No.4 + Leg-Spin Option"),
    (99, "Marcus Stoinis", "AR", "Australia", True, "PBKS", 86, 86, 72, 1.50, 10.00, "Big-Game All-Rounder | Finisher"),
    (100, "Mitchell Marsh", "AR", "Australia", True, "LSG", 86, 87, 74, 1.50, 10.00, "Aggressive Top-Order Pace AR"),
    (101, "Sam Curran", "AR", "England", True, "CSK", 85, 76, 84, 1.50, 9.50, "Left-Arm Swing + Smart Batting"),
    (102, "Yusuf Pathan", "AR", "India", False, "KKR", 86, 88, 62, 1.50, 10.00, "3x Champion | Explosive Power-Hitter"),
    (103, "Jacques Kallis", "AR", "South Africa", True, "KKR", 87, 86, 78, 1.50, 10.50, "2x Title Winner | 2427 Runs & 65 Wkts"),
    (104, "Albie Morkel", "AR", "South Africa", True, "CSK", 84, 83, 78, 1.50, 8.50, "CSK Legend | 85 Wickets & Brutal Sixes"),
    (105, "R Ashwin", "AR", "India", False, "CSK", 86, 66, 87, 1.50, 9.50, "Chess-Master Spinner | 180+ Wickets"),
    (106, "Prashant Veer", "AR", "India", False, "CSK", 85, 81, 80, 1.50, 13.50, "2026 Record ₹14.20 Cr Uncapped AR Buy"),
    (107, "Washington Sundar", "AR", "India", False, "GT", 84, 72, 83, 1.00, 8.50, "Powerplay Spin + Left-Hand Bat"),
    (108, "Marco Jansen", "AR", "South Africa", True, "PBKS", 85, 70, 86, 1.00, 9.50, "Bounce + Left-Arm Powerplay Swing"),
    (109, "Krunal Pandya", "AR", "India", False, "RCB", 84, 74, 84, 1.00, 8.00, "Multi-Title Winning Smart Spin AR"),
    (110, "Rachin Ravindra", "AR", "New Zealand", True, "CSK", 84, 85, 66, 1.00, 8.00, "Classy Left-Hander + Useful Spin"),
    (111, "Will Jacks", "AR", "England", True, "MI", 84, 86, 62, 1.00, 8.00, "Century Hitter + Powerplay Off-Spin"),
    (112, "Moeen Ali", "AR", "England", True, "KKR", 82, 81, 76, 1.00, 6.50, "Off-Spin Control + Left-Hand Power"),
    (113, "Mitchell Santner", "AR", "New Zealand", True, "MI", 82, 68, 84, 1.00, 6.50, "Ultra-Economical Finger Spinner"),
    (114, "Shakib Al Hasan", "AR", "Bangladesh", True, "KKR", 82, 76, 80, 1.00, 6.00, "2x KKR Champion | Balanced Spin AR"),
    (115, "Chris Morris", "AR", "South Africa", True, "DC", 82, 76, 82, 1.00, 6.50, "Death Pace + Explosive Lower-Order Bat"),
    (116, "Irfan Pathan", "AR", "India", False, "PBKS", 81, 72, 80, 1.00, 5.50, "Classic Swing AR | 80 IPL Wickets"),
    (117, "Rahul Tewatia", "AR", "India", False, "GT", 81, 82, 60, 1.00, 6.50, "Last-Over Miracle Chaser"),
    (118, "Shardul Thakur", "AR", "India", False, "CSK", 79, 64, 79, 0.75, 4.75, "Partnership Breaker + Handy Cameos"),
    (119, "Romario Shepherd", "AR", "West Indies", True, "RCB", 80, 78, 76, 0.75, 5.25, "Brutal Death-Over Striker + Pace"),
    (120, "Azmatullah Omarzai", "AR", "Afghanistan", True, "PBKS", 81, 74, 79, 0.75, 5.75, "New-Ball Swing + Clean Ball-Striker"),
    (121, "Harpreet Brar", "AR", "India", False, "PBKS", 80, 62, 81, 0.75, 5.00, "Tight Left-Arm Spin vs Right-Handers"),
    (122, "Shahbaz Ahmed", "AR", "India", False, "LSG", 80, 74, 78, 0.75, 5.00, "Left-Arm Spin AR | Finisher Cameos"),
    (123, "Ramandeep Singh", "AR", "India", False, "KKR", 80, 78, 62, 0.50, 5.00, "Emerging Finisher & Elite Fielder"),

    # --- BOWLERS (47) ---
    (124, "Jasprit Bumrah", "BOWL", "India", False, "MI", 98, 22, 99, 2.00, 24.50, "Cheat Code | Econ 6.8 | Yorker King"),
    (125, "Lasith Malinga", "BOWL", "Sri Lanka", True, "MI", 96, 16, 97, 2.00, 20.50, "Slinga Legend | 170 Wkts | 4x Champion"),
    (126, "Rashid Khan", "BOWL", "Afghanistan", True, "GT", 96, 62, 96, 2.00, 20.50, "Best T20 Leg-Spinner | Clutch Bat"),
    (127, "Yuzvendra Chahal", "BOWL", "India", False, "PBKS", 94, 14, 95, 2.00, 17.50, "All-Time #1 Wickets (231+) | Purple Cap"),
    (128, "Bhuvneshwar Kumar", "BOWL", "India", False, "RCB", 93, 30, 94, 2.00, 16.00, "2x Purple Cap | 28 Wkts in 2026!"),
    (129, "Kagiso Rabada", "BOWL", "South Africa", True, "GT", 94, 30, 95, 2.00, 18.00, "2026 Purple Cap (29 Wkts!) | 2x Winner"),
    (130, "Arshdeep Singh", "BOWL", "India", False, "PBKS", 92, 20, 93, 2.00, 17.50, "Left-Arm Swing + Death Specialist"),
    (131, "Matheesha Pathirana", "BOWL", "Sri Lanka", True, "KKR", 92, 12, 93, 2.00, 18.00, "2026 ₹18 Cr KKR Buy | Death Yorker Ace"),
    (132, "Trent Boult", "BOWL", "New Zealand", True, "MI", 91, 22, 92, 2.00, 14.50, "First-Over Wicket Machine"),
    (133, "Mitchell Starc", "BOWL", "Australia", True, "DC", 90, 32, 91, 2.00, 13.50, "Big-Match Left-Arm Thunderbolt"),
    (134, "Kuldeep Yadav", "BOWL", "India", False, "DC", 91, 24, 92, 2.00, 14.50, "Left-Arm Wrist Spin Magician"),
    (135, "Varun Chakaravarthy", "BOWL", "India", False, "KKR", 91, 16, 92, 2.00, 14.50, "Unreadable Mystery Spinner"),
    (136, "Mohammed Shami", "BOWL", "India", False, "SRH", 90, 18, 92, 2.00, 13.50, "Purple Cap Winner | Seam Master"),
    (137, "Shane Warne", "BOWL", "Australia", True, "RR", 91, 44, 92, 2.00, 14.00, "First-Ever IPL Champion Captain-Spinner"),
    (138, "Dale Steyn", "BOWL", "South Africa", True, "SRH", 92, 22, 94, 2.00, 15.00, "Steyn Gun | All-Time Pace Icon"),
    (139, "Harbhajan Singh", "BOWL", "India", False, "MI", 88, 42, 89, 1.50, 10.50, "150 Wickets | 4x IPL Champion"),
    (140, "Zaheer Khan", "BOWL", "India", False, "RCB", 86, 22, 88, 1.50, 9.00, "Master Left-Arm Swing | 102 Wickets"),
    (141, "Josh Hazlewood", "BOWL", "Australia", True, "RCB", 90, 18, 91, 1.50, 13.50, "Relentless Hard-Length Metronome"),
    (142, "Mohammed Siraj", "BOWL", "India", False, "GT", 89, 18, 90, 1.50, 12.50, "2025 Most Dot Balls | Fiery New-Ball Ace"),
    (143, "Prasidh Krishna", "BOWL", "India", False, "RR", 90, 14, 91, 1.50, 14.00, "2025 Purple Cap (25 Wkts) | High Bounce"),
    (144, "Jofra Archer", "BOWL", "England", True, "RR", 88, 36, 89, 1.50, 12.00, "2020 MVP | Express Pace & Yorkers"),
    (145, "Ravi Bishnoi", "BOWL", "India", False, "LSG", 87, 18, 88, 1.50, 11.00, "Zippy Googly Specialist"),
    (146, "Mayank Yadav", "BOWL", "India", False, "LSG", 86, 16, 89, 1.50, 11.00, "155 kmph Raw Express Pace"),
    (147, "Harshit Rana", "BOWL", "India", False, "KKR", 86, 28, 87, 1.50, 10.00, "Hit-the-Deck Enforcer | Champion"),
    (148, "Noor Ahmad", "BOWL", "Afghanistan", True, "CSK", 86, 22, 87, 1.50, 10.00, "Young Left-Arm Wrist Spinner"),
    (149, "Piyush Chawla", "BOWL", "India", False, "KKR", 86, 34, 87, 1.50, 9.50, "All-Time Top-5 Wickets (181)"),
    (150, "Amit Mishra", "BOWL", "India", False, "DC", 86, 26, 88, 1.50, 9.50, "3 IPL Hat-Tricks | 174 Wickets"),
    (151, "Imran Tahir", "BOWL", "South Africa", True, "CSK", 85, 16, 87, 1.50, 9.00, "Purple Cap Winner | Passionate Leggie"),
    (152, "Anil Kumble", "BOWL", "India", False, "RCB", 86, 20, 88, 1.50, 9.50, "5/5 Legend | Econ 6.58 All-Time"),
    (153, "Ashish Nehra", "BOWL", "India", False, "SRH", 85, 14, 87, 1.50, 8.50, "106 Wickets | Left-Arm Seam Ace"),
    (154, "T Natarajan", "BOWL", "India", False, "DC", 85, 12, 87, 1.00, 9.50, "Consistent Left-Arm Yorker Pro"),
    (155, "Wanindu Hasaranga", "BOWL", "Sri Lanka", True, "RR", 85, 52, 86, 1.00, 8.50, "Wicket-Taking Leggie + Handy Bat"),
    (156, "Harshal Patel", "BOWL", "India", False, "SRH", 85, 28, 86, 1.00, 8.50, "2x Purple Cap | Slower-Ball Craft"),
    (157, "Anrich Nortje", "BOWL", "South Africa", True, "KKR", 85, 16, 87, 1.00, 9.00, "155 kmph Express Pace Bullet"),
    (158, "Mukesh Kumar", "BOWL", "India", False, "DC", 81, 14, 83, 1.00, 6.00, "Accurate India Seam & Reverse Swing"),
    (159, "Maheesh Theekshana", "BOWL", "Sri Lanka", True, "RR", 83, 20, 84, 1.00, 6.75, "CSK Champion | Carrom-Ball PP Ace"),
    (160, "Mustafizur Rahman", "BOWL", "Bangladesh", True, "CSK", 83, 14, 85, 1.00, 6.75, "Tricky Cutters & Death Control"),
    (161, "Avesh Khan", "BOWL", "India", False, "LSG", 83, 18, 84, 1.00, 7.50, "Strong Death & Middle-Over Seamer"),
    (162, "Sandeep Sharma", "BOWL", "India", False, "RR", 83, 16, 84, 1.00, 7.00, "Underrated Powerplay & Death Ace"),
    (163, "Deepak Chahar", "BOWL", "India", False, "MI", 82, 34, 83, 1.00, 7.00, "Powerplay Swing + Useful Bat"),
    (164, "Khaleel Ahmed", "BOWL", "India", False, "CSK", 82, 14, 83, 1.00, 6.50, "Left-Arm Powerplay Angle"),
    (165, "Lockie Ferguson", "BOWL", "New Zealand", True, "PBKS", 81, 20, 82, 0.75, 5.50, "150 kmph Enforcer"),
    (166, "Nathan Ellis", "BOWL", "Australia", True, "CSK", 82, 20, 84, 0.75, 6.50, "Master of Slower Balls & Death"),
    (167, "Yash Dayal", "BOWL", "India", False, "RCB", 82, 16, 84, 0.75, 6.25, "RCB Title-Winning Left-Arm Quick"),
    (168, "Mohit Sharma", "BOWL", "India", False, "DC", 82, 14, 84, 0.75, 6.00, "Purple Cap Winner | Slower-Ball Pro"),
    (169, "Digvesh Rathi", "BOWL", "India", False, "LSG", 80, 14, 82, 0.75, 5.25, "Breakout Mystery Spinner | Econ 7.3"),
    (170, "Suyash Sharma", "BOWL", "India", False, "RCB", 80, 12, 82, 0.50, 4.75, "Zesty Young Title-Winning Leg-Spinner"),
]


class Command(BaseCommand):
    help = "Seeds the curated Top 170 All-Time IPL (2008–2026) players across BAT, WK, AR, BOWL."

    def handle(self, *args, **options):
        curated_names = {entry[1] for entry in PLAYERS_DATA}
        created_count = 0
        updated_count = 0

        for (
            rank, name, role, country, is_overseas, prev_team,
            star, bat, bowl, base_price, projected, stats
        ) in PLAYERS_DATA:
            _, created = Player.objects.update_or_create(
                name=name,
                defaults={
                    "pool_rank": rank,
                    "role": role,
                    "country": country,
                    "is_overseas": is_overseas,
                    "previous_team": prev_team,
                    "star_rating": star,
                    "batting_rating": bat,
                    "bowling_rating": bowl,
                    "base_price": Decimal(str(base_price)),
                    "projected_value": Decimal(str(projected)),
                    "stats_summary": stats,
                },
            )
            if created:
                created_count += 1
            else:
                updated_count += 1

        # Safely remove old filler players not in the curated 170 list,
        # skipping any player currently referenced by an existing room/bid/vote.
        old_players = Player.objects.exclude(name__in=curated_names)
        referenced_ids = (
            set(RoomPlayer.objects.values_list("player_id", flat=True))
            | set(Bid.objects.values_list("player_id", flat=True))
            | set(TeamVote.objects.values_list("player_id", flat=True))
            | set(
                AuctionRoom.objects.exclude(current_player_id__isnull=True)
                .values_list("current_player_id", flat=True)
            )
        )
        deletable = old_players.exclude(id__in=referenced_ids)
        deleted_count, _ = deletable.delete()
        skipped_count = old_players.filter(id__in=referenced_ids).count()

        msg = (
            f"Seeded {len(PLAYERS_DATA)} curated IPL players "
            f"({created_count} created, {updated_count} updated, "
            f"{deleted_count} old filler removed"
        )
        if skipped_count:
            msg += f", {skipped_count} old kept (referenced by existing rooms)"
        msg += f"). Total in DB: {Player.objects.count()}."
        self.stdout.write(self.style.SUCCESS(msg))
