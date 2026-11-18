private import MOSAICO::*;

package CookingWorkflow {
    action def PrepareMeal {
        solutionAgent : SolutionAgent;

        action washVegetables : Step {
            agent = solutionAgent;
        }
        action chopVegetables : Step {
            agent = solutionAgent;
        }
        action heatOven : Step {
            agent = solutionAgent;
        }
        action bakeDish : Step {
            agent = solutionAgent;
        }
        action serveMeal : Step {
            agent = solutionAgent;
        }

        first start then washVegetables;
        first washVegetables then chopVegetables;
        first chopVegetables then heatOven;
        first heatOven then bakeDish;
        first bakeDish then serveMeal;
        first serveMeal then done;
    }
}
