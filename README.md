# Bear-Grylls-Bot

# Project Goal: 
The main goal for our project is to create a system that accurately simulates a rescue drone operation in a realistic virtual environment while including user input options. The system will be composed of multiple components, and each are integrated in a way that allows for each component to be developed independent of other components. The core component is the **Environment Component**, which generates and holds the virtual environment and is responsible for obstacle generation as well. To simulate the drone the **Navigation Component** holds all drone data, and handles autonomous navigation and obstacle avoidance and target detection. The **Display Component** will display the virtual environment and the drone as well as its objectives in real time in a manner that is accessible and easily understandable for users. This will complement the **Interface Component** which presents the user with input options such as area targeting.


# Primary Users: 
Search and Rescue drone operator, Product Owner, Software Licensing team of Search and Rescue department, Leader responsible for training operators to use the software

# Functional Requirements

# Nonfunctional Requirements

NFR-01  Performance
The simulation shall initialize within 5 seconds under the agreed testing environment.

NFR-02  Response Time
The system shall process operator commands within 1 second during normal operation.

NFR-03  Reliability
The system shall complete at least 95% of predefined test missions without an unexpected software failure.

NFR-04  Accuracy
The target detection component shall correctly identify at least 90% of detectable targets across the agreed test scenarios.

NFR-05  Usability
A new operator shall be able to start a basic search mission within 3 minutes using the provided instructions.

NFR-06 Maintainability
The software shall separate navigation, obstacle detection, target detection, and user interaction into independently testable components.

NFR-07 Compatibility
The application shall run successfully in the team's documented development environment.

NFR-08 Safety
The simulated drone shall avoid collisions in at least 95% of the team's predefined obstacle-avoidance tests.

NFR-09 Testability
Each major functional component shall have documented test cases covering expected behavior and at least one failure condition.

NFR-10 Documentation
The GitHub repository shall contain setup instructions, execution instructions, dependencies, and a description of the main system components.



## Team Members
- Jason Chen
- Mahad Awais
- Aung Aung Myint Myat
- Andrew Gustafson
- Connor Powers
- Abdul Wahid Khan  
- Muhammad Ali Badar Bajwa
