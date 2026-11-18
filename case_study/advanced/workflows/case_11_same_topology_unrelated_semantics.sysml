private import ScalarValues::*;

package CookingWorkflow {
    action def PrepareDinner {

        attribute isValid : Boolean;

        action gatherIngredients;
        action inspectProduce;
        action discardProduce;
        action boilWater;
        action chopVegetables;
        action serveDinner;

        first start then gatherIngredients;
        first gatherIngredients then inspectProduce;

        decide validityDecision;
        first inspectProduce then validityDecision;
        first validityDecision;
            if isValid then parallelFork;
            else discardProduce;
        first discardProduce then done;

        fork parallelFork;
        first parallelFork then boilWater;
        first parallelFork then chopVegetables;

        join parallelJoin;
        first boilWater then parallelJoin;
        first chopVegetables then parallelJoin;
        first parallelJoin then serveDinner;
        first serveDinner then done;
    }
}
