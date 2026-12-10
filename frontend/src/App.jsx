import React, { useState } from "react";

import Navbar from "./components/Navbar";
import Sidebar from "./components/Sidebar";

function App() {

  const [activePage, setActivePage] = useState("Dashboard");

  return (

    <div className="app-container">

      <Sidebar
        activePage={activePage}
        setActivePage={setActivePage}
      />

      <main className="main-section">

        <Navbar />

        <div className="content-area">

          <div className="welcome-section">

            <div>
              <h2>{activePage}</h2>

              <p>
                Welcome to your smart medicine management platform.
              </p>
            </div>

            <span className="date-label">
              Healthcare Management System
            </span>

          </div>

          <div className="placeholder-card">

            <div className="placeholder-icon">✚</div>

            <h3>{activePage}</h3>

            <p>
              Your {activePage.toLowerCase()} module
              will be developed in the upcoming phase.
            </p>

          </div>

        </div>

      </main>

    </div>

  );

}

export default App;
